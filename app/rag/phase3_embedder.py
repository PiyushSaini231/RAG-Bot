"""PHASE 3 — EMBEDDING + INDEXING

Embeds every chunk with all-MiniLM-L6-v2 (384-d, L2-normalised) and stores it in a
persistent ChromaDB collection using cosine distance.

The model runs through ChromaDB's bundled ONNX build of all-MiniLM-L6-v2 (onnxruntime),
so no PyTorch is needed: ~1.3 GB smaller install and far less RAM, which lets the app
run on small hosts such as Render's free tier. The model files are cached inside the
project (data/models/) so a build step can download them once.
The collection is rebuilt from scratch on every run (idempotent ingest).
"""
from __future__ import annotations

import os
from functools import lru_cache

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import chromadb  # noqa: E402
import numpy as np  # noqa: E402
from chromadb.config import Settings  # noqa: E402
from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2  # noqa: E402

from app import config  # noqa: E402
from app.rag.phase2_chunker import read_chunks  # noqa: E402


class _ProjectMiniLM(ONNXMiniLM_L6_V2):
    # Keep the downloaded model inside the project instead of ~/.cache.
    DOWNLOAD_PATH = config.MODELS_DIR / "onnx" / ONNXMiniLM_L6_V2.MODEL_NAME


@lru_cache(maxsize=1)
def get_model() -> ONNXMiniLM_L6_V2:
    return _ProjectMiniLM(preferred_providers=["CPUExecutionProvider"])


def embed(texts: list[str]) -> list[list[float]]:
    vecs = np.asarray(get_model()(texts), dtype=np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12  # cosine-ready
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
