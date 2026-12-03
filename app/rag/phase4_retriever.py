"""PHASE 4 — RETRIEVAL

1. Detect which scheme the question is about (alias match) -> Chroma metadata filter.
2. Embed the query with the same MiniLM model used at indexing time.
3. Return top-k chunks with cosine similarity scores.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from app import config
from app.rag.phase3_embedder import embed, get_collection

AMC_HINTS = ["amc", "fund house", "hdfc mutual fund", "hdfc amc", "asset management", "sponsor",
             "trustee", "ceo", "managing director", "how to invest", "cio", "total aum"]


STOPWORDS = set("""a an the of for to in on is are was what whats which who whom how much many does do
did be by and or with about tell me please hdfc fund funds scheme direct plan growth mutual its it this that
there any i my can you""".split())
LEXICAL_WEIGHT = 0.15


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS and len(t) > 1}


@dataclass
class RetrievedChunk:
    id: str
    text: str
    metadata: dict
    score: float


def detect_schemes(query: str) -> list[str]:
    q = " " + re.sub(r"[^a-z0-9 ]+", " ", query.lower()) + " "
    q = re.sub(r"\s+", " ", q)
    found = []
    for scheme, aliases in config.SCHEME_ALIASES.items():
        for a in aliases:
            a_norm = " " + re.sub(r"[^a-z0-9 ]+", " ", a.lower()).strip() + " "
            if a_norm in q:
                found.append(scheme)
                break
    if not found and any(h in query.lower() for h in AMC_HINTS):
        found.append("amc")
    return found


def retrieve(query: str, top_k: int = config.TOP_K) -> list[RetrievedChunk]:
    schemes = detect_schemes(query)
    where = None
    if len(schemes) == 1:
        where = {"scheme": schemes[0]}
    elif len(schemes) > 1:
        where = {"scheme": {"$in": schemes}}
        top_k = max(top_k, 3 * len(schemes))

    col = get_collection()
    res = col.query(
        query_embeddings=embed([query]),
        n_results=min(top_k * 3, col.count()),
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    # Hybrid re-rank: dense cosine similarity + small lexical-overlap bonus
    # (helps abbreviations like "MD", "TER", "AUM" that MiniLM embeds weakly).
    q_tokens = _tokens(query)
    out = []
    for i, d, m, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        overlap = len(q_tokens & _tokens(d)) / len(q_tokens) if q_tokens else 0.0
        out.append(RetrievedChunk(id=i, text=d, metadata=m,
                                  score=round((1 - dist) + LEXICAL_WEIGHT * overlap, 4)))
    return sorted(out, key=lambda c: c.score, reverse=True)[:top_k]


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What is the exit load of HDFC Mid Cap Fund?"
    print(f"Query: {q}\nDetected schemes: {detect_schemes(q)}")
    for c in retrieve(q):
        print(f"  {c.score:.3f}  {c.id:<28} {c.text[:100]}")
