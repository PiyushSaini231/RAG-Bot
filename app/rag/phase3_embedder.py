"""PHASE 3 — EMBEDDING + INDEXING

Embeds every chunk with sentence-transformers/all-MiniLM-L6-v2 (384-d, L2-normalised)
and stores it in a persistent ChromaDB collection using cosine distance.
The collection is rebuilt from scratch on every run (idempotent ingest).
"""
from __future__ import annotations

import os
from functools import lru_cache

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import chromadb  # noqa: E402
from chromadb.config import Settings  # noqa: E402
from sentence_transformers import SentenceTransformer  # noqa: E402

from app import config  # noqa: E402
from app.rag.phase2_chunker import read_chunks  # noqa: E402


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    return SentenceTransformer(config.EMBEDDING_MODEL)


def embed(texts: list[str]) -> list[list[float]]:
    vecs = get_model().encode(texts, batch_size=32, normalize_embeddings=True,
                              show_progress_bar=False)
    return vecs.tolist()


@lru_cache(maxsize=1)
def get_client() -> chromadb.api.ClientAPI:
    config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR),
                                     settings=Settings(anonymized_telemetry=False))


def get_collection():
    return get_client().get_collection(config.CHROMA_COLLECTION)


def run() -> int:
    chunks = read_chunks()
    client = get_client()
    try:
        client.delete_collection(config.CHROMA_COLLECTION)
    except Exception:
        pass
    col = client.create_collection(config.CHROMA_COLLECTION, metadata={"hnsw:space": "cosine"})
    col.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[c["metadata"] for c in chunks],
        embeddings=embed([c["text"] for c in chunks]),
    )
    print(f"[Phase 3] embedded {len(chunks)} chunks with {config.EMBEDDING_MODEL} "
          f"-> ChromaDB '{config.CHROMA_COLLECTION}' at {config.CHROMA_DIR}")
    return len(chunks)


if __name__ == "__main__":
    run()
