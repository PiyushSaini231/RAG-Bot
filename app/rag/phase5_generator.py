"""PHASE 5 — GENERATION (Groq, Mistral AI or Google Gemini — set LLM_PROVIDER)

Builds a numbered context from retrieved chunks and asks the LLM for a grounded,
<=3-sentence, facts-only answer as JSON: {"answer", "source_id", "found"}.
The citation URL is taken from the chosen chunk's metadata — never typed by the LLM.

Provider is chosen by LLM_PROVIDER in .env. If that provider's API key is not set, an
extractive fallback answers from the top chunk so the
demo keeps working.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import time
from dataclasses import dataclass
from functools import lru_cache

import requests

from app import config
from app.rag.phase4_retriever import RetrievedChunk, retrieve

log = logging.getLogger("faq.generator")

SYSTEM_PROMPT = """You are a facts-only FAQ assistant for HDFC Mutual Fund schemes, using data from Groww scheme pages.

Rules (follow strictly):
1. Answer ONLY using the numbered CONTEXT passages. Never use outside knowledge.
2. Maximum 3 short sentences. Plain text, no markdown, no bullet points, no URLs.
3. State facts exactly as written in the context (numbers, %, ₹ amounts, names). Always name the scheme.
4. Never give investment advice, opinions, recommendations, or buy/sell/hold suggestions.
5. Never state, compute, compare or predict returns or performance.
6. If the context does not contain the answer, set "found" to false and say briefly that this information is not available in the indexed sources.
7. Pick the single passage number that best supports your answer as "source_id".

Respond with JSON only: {"answer": "<text>", "source_id": <int>, "found": <true|false>}"""


@dataclass
class Generation:
    answer: str
    chunk: RetrievedChunk | None
    found: bool
    mode: str  # "groq" | "mistral" | "gemini" | "extractive"


# --------------------------------------------------------------------------- utils
_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_SENT_RE = re.compile(
    r"(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bLtd\.)(?<!\bNo\.)(?<!\bvs\.)(?<!\bSt\.)(?<!\bCo\.)"
    r"(?<=[.!?])\s+(?=[A-Z₹0-9\"'(])")


def limit_sentences(text: str, n: int = config.MAX_ANSWER_SENTENCES) -> str:
    text = re.sub(r"\s+", " ", _URL_RE.sub("", text)).strip()
    text = text.replace("**", "").replace("`", "")
    sents = [s.strip() for s in _SENT_RE.split(text) if s.strip()]
    out = " ".join(sents[:n])
    if out and out[-1] not in ".!?":
        out += "."
    return out


def build_context(chunks: list[RetrievedChunk]) -> str:
    return "\n\n".join(f"[{i}] (source: {c.metadata['title']})\n{c.text}"
                       for i, c in enumerate(chunks, 1))


# --------------------------------------------------------------------------- LLM providers
class LLMHTTPError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


TRANSIENT = (429, 500, 502, 503, 504)


def _openai_compatible_complete(url: str, api_key: str, model: str, prompt: str) -> str:
    """Chat-completions call for OpenAI-compatible APIs (Groq, Mistral) over plain HTTPS."""
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json", "Accept": "application/json"},
        json={
            "model": model,
            "temperature": config.LLM_TEMPERATURE,
            "max_tokens": 1024,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": prompt}],
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise LLMHTTPError(resp.status_code, resp.text[:200])
    text = resp.json()["choices"][0]["message"]["content"] or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # reasoning models (e.g. Qwen)


@lru_cache(maxsize=1)
def _gemini_client():
    from google import genai
    return genai.Client(api_key=config.GEMINI_API_KEY)


def _gemini_complete(model: str, prompt: str) -> str:
    from google.genai import types
    resp = _gemini_client().models.generate_content(
        model=model, contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=config.LLM_TEMPERATURE,
            max_output_tokens=2048,  # headroom for "thinking" models
            response_mime_type="application/json",
        ),
    )
    return resp.text or ""


def _complete(model: str, prompt: str) -> str:
    if config.LLM_PROVIDER == "groq":
        return _openai_compatible_complete(config.GROQ_API_URL, config.GROQ_API_KEY, model, prompt)
    if config.LLM_PROVIDER == "mistral":
        return _openai_compatible_complete(config.MISTRAL_API_URL, config.MISTRAL_API_KEY, model, prompt)
    return _gemini_complete(model, prompt)


def _call_llm(question: str, chunks: list[RetrievedChunk]) -> dict:
    prompt = f"CONTEXT:\n{build_context(chunks)}\n\nQUESTION: {question}"
    # Retry transient errors (overloaded / rate-limited) on the primary model,
    # then try the backup model once before giving up.
    plan = [config.LLM_MODEL] * config.LLM_RETRIES
    if config.LLM_FALLBACK_MODEL and config.LLM_FALLBACK_MODEL != config.LLM_MODEL:
        plan.append(config.LLM_FALLBACK_MODEL)
    last_exc: Exception | None = None
    for attempt, model in enumerate(plan):
        try:
            raw = _complete(model, prompt).strip()
            break
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code not in TRANSIENT and not isinstance(exc, requests.exceptions.Timeout):
                raise  # bad key / bad request: retrying won't help
            last_exc = exc
            log.warning("%s %s returned %s (attempt %d/%d)", config.LLM_PROVIDER, model, code,
                        attempt + 1, len(plan))
            if attempt + 1 < len(plan):
                time.sleep(min(2 ** attempt, 4))
    else:
        raise last_exc  # type: ignore[misc]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            return json.loads(m.group(0))
        return {"answer": raw, "source_id": 1, "found": bool(raw)}


# --------------------------------------------------------------------------- extractive fallback
def _extractive(chunks: list[RetrievedChunk]) -> Generation:
    top = chunks[0]
    if top.score < max(config.MIN_SIMILARITY, 0.4):
        return Generation("", top, False, "extractive")
    body = top.text.split(" — ", 1)[-1]
    body = body.split(": ", 1)[-1] if ": " in body[:70] else body
    return Generation(limit_sentences(body), top, True, "extractive")


# --------------------------------------------------------------------------- main
def generate(question: str, chunks: list[RetrievedChunk]) -> Generation:
    if not chunks:
        return Generation("", None, False, config.llm_mode())
    if not config.llm_ready():
        return _extractive(chunks)

    try:
        data = _call_llm(question, chunks)
    except Exception as exc:  # bad key, quota, network -> degrade gracefully
        log.warning("LLM call failed (%s: %s); using extractive fallback",
                    type(exc).__name__, str(exc)[:160])
        return _extractive(chunks)
    try:
        idx = int(data.get("source_id") or 1)
    except (TypeError, ValueError):
        idx = 1
    idx = idx if 1 <= idx <= len(chunks) else 1
    found = bool(data.get("found", True))
    answer = limit_sentences(str(data.get("answer", "")))
    return Generation(answer, chunks[idx - 1], found and bool(answer), config.LLM_PROVIDER)


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What is the lock-in period of HDFC ELSS?"
    g = generate(q, retrieve(q))
    print(f"[{g.mode}] found={g.found}\n{g.answer}\nsource: {g.chunk.metadata['url'] if g.chunk else '-'}")
