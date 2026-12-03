"""FastAPI server: chat API + static UI.

Privacy: questions are never logged or stored. Only the response type is logged.
"""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import config
from app.rag.pipeline import answer_question, corpus_last_updated

log = logging.getLogger("faq")
for _noisy in ("httpx", "huggingface_hub", "sentence_transformers"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

STATIC_DIR = Path(__file__).parent / "static"
app = FastAPI(title="HDFC MF FAQ Assistant", docs_url="/api/docs")


class ChatRequest(BaseModel):
    question: str


@app.on_event("startup")
def _warmup() -> None:
    # Load the embedding model + Chroma once so the first question is fast.
    try:
        from app.rag.phase4_retriever import retrieve
        retrieve("expense ratio")
        log.info("Retriever warm. LLM mode: %s (%s)", config.llm_mode(), config.LLM_MODEL)
    except Exception as exc:  # index missing etc.
        log.warning("Warm-up failed (run `python -m scripts.ingest`): %s", exc)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/meta")
def meta():
    return {
        "amc": "HDFC Mutual Fund",
        "sources": [{"title": p["title"], "url": p["url"], "id": p["doc_id"]} for p in config.SOURCE_PAGES],
        "last_updated": corpus_last_updated(),
        "examples": config.EXAMPLE_QUESTIONS,
        "disclaimer": config.DISCLAIMER,
        "mode": config.llm_mode(),
        "provider": config.LLM_PROVIDER,
        "model": config.LLM_MODEL if config.llm_ready() else None,
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    q = (req.question or "").strip()
    if not q:
        return JSONResponse({"type": "error", "answer": "Please type a question."}, status_code=400)
    if len(q) > config.MAX_QUESTION_CHARS:
        return JSONResponse({"type": "error",
                             "answer": f"Please keep questions under {config.MAX_QUESTION_CHARS} characters."},
                            status_code=400)
    try:
        resp = answer_question(q)
    except Exception as exc:
        log.exception("pipeline error: %s", type(exc).__name__)
        return JSONResponse({"type": "error",
                             "answer": "Something went wrong while answering. Please try again."},
                            status_code=500)
    log.info("answered type=%s mode=%s", resp["type"], resp.get("mode"))
    return resp


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
