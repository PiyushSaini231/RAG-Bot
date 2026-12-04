"""Query orchestrator: Guardrails -> Phase 4 Retrieval -> Phase 5 Generation -> formatting.

Every response carries exactly one source link and a "last updated" date.
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache

from app import config
from app.rag import guardrails
from app.rag.phase4_retriever import detect_schemes, retrieve
from app.rag.phase5_generator import generate

AMC_PAGE = next(p for p in config.SOURCE_PAGES if p["doc_id"] == "amc")


def _fmt_date(iso: str | None) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return iso or "unknown"


@lru_cache(maxsize=1)
def corpus_last_updated() -> str:
    dates = []
    for p in config.RAW_DIR.glob("*.json"):
        try:
            dates.append(json.loads(p.read_text()).get("fetched_at"))
        except Exception:
            pass
    return _fmt_date(max(d for d in dates if d)) if any(dates) else "not ingested yet"


def _resp(kind: str, answer: str, title: str, url: str, last_updated: str | None = None,
          mode: str = "rules") -> dict:
    return {
        "type": kind,
        "answer": answer,
        "source": {"title": title, "url": url},
        "last_updated": last_updated or corpus_last_updated(),
        "mode": mode,
    }


def _clarify() -> dict:
    names = [p["title"] for p in config.SOURCE_PAGES if p["page_type"] == "scheme"]
    return _resp(
        "clarify",
        "Which scheme do you mean? I have facts for " + ", ".join(names[:-1]) + " and "
        + names[-1] + ". Please include the scheme name in your question.",
        AMC_PAGE["title"], AMC_PAGE["url"])


def answer_question(question: str) -> dict:
    q = (question or "").strip()

    gr = guardrails.check(q)
    if gr.kind == "pii":
        return _resp(
            "pii",
            "For your safety, I can't accept personal details such as PAN, Aadhaar, account numbers, "
            "OTPs, email addresses or phone numbers, and nothing you typed has been stored. "
            "Please rephrase your question without personal information.",
            config.EDUCATION_LINK["title"], config.EDUCATION_LINK["url"])
    if gr.kind == "advice":
        return _resp(
            "refusal",
            "I can only share factual information about schemes and can't offer opinions or "
            "recommendations on buying, selling or choosing funds. You can ask me about facts like "
            "expense ratio, exit load, minimum SIP, lock-in, riskometer or benchmark. "
            "For guidance on making investment decisions, see the investor education resources linked below.",
            config.EDUCATION_LINK["title"], config.EDUCATION_LINK["url"])
    if gr.kind == "performance":
        return _resp(
            "performance",
            "I don't compute, compare or quote fund returns or performance. "
            "Please refer to the official HDFC Mutual Fund factsheet linked below for performance data.",
            config.FACTSHEET_LINK["title"], config.FACTSHEET_LINK["url"])

    chunks = retrieve(q)

    # No scheme named, but the closest facts are per-scheme ones (e.g. "Expense ratio").
    # Picking one scheme would be a guess, so we ask instead — but only once the LLM has
    # confirmed the question is answerable from those facts. Otherwise questions the
    # sources don't cover (e.g. "How to download a capital-gains statement?") would get
    # a pointless "which scheme?" instead of an honest "not found".
    needs_scheme = bool(chunks) and not detect_schemes(q) and chunks[0].metadata.get("scheme") != "amc"
    if needs_scheme and not config.llm_ready():
        return _clarify()  # offline mode can't judge relevance; keep the safe behaviour

    chunks = [c for c in chunks if c.score >= config.MIN_SIMILARITY]
    llm_q = q
    if needs_scheme:
        llm_q = (f"{q}\n\n(Note: the user did not name a scheme. Set \"found\" to true if the "
                 "context contains the requested fact for at least one scheme; set it to false "
                 "only if the context does not contain this kind of information at all.)")
    gen = generate(llm_q, chunks)

    if gen.found and needs_scheme and (gen.mode == "extractive"
                                       or (gen.chunk and gen.chunk.metadata.get("scheme") != "amc")):
        return _clarify()

    if not gen.found or not gen.chunk:
        src = gen.chunk.metadata if gen.chunk else {"title": AMC_PAGE["title"], "url": AMC_PAGE["url"]}
        return _resp(
            "not_found",
            "I couldn't find this information in the official pages I'm limited to. "
            "Please check the source page linked below for more details.",
            src["title"], src["url"], mode=gen.mode)

    m = gen.chunk.metadata
    return _resp("answer", gen.answer, m["title"], m["url"], _fmt_date(m.get("fetched_at")), gen.mode)


if __name__ == "__main__":
    import sys
    print(json.dumps(answer_question(" ".join(sys.argv[1:]) or "ELSS lock-in?"), indent=2,
                     ensure_ascii=False))
