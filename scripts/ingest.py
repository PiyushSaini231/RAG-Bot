"""Run the offline ingestion pipeline: Phase 1 (Loading) -> Phase 2 (Chunking) -> Phase 3 (Embedding).

    python -m scripts.ingest              # re-fetch the 5 pages, then chunk + embed
    python -m scripts.ingest --skip-load  # reuse data/raw/ (no network fetch) — used for deploys
"""
import sys

from app import config
from app.rag import phase1_loader, phase2_chunker, phase3_embedder


def main() -> None:
    skip_load = "--skip-load" in sys.argv
    if skip_load and any(config.RAW_DIR.glob("*.json")):
        print("=== Phase 1: Loading — skipped, using saved pages in data/raw/ ===")
    else:
        print("=== Phase 1: Loading ===")
        phase1_loader.run()
    print("=== Phase 2: Chunking ===")
    phase2_chunker.run()
    print("=== Phase 3: Embedding + Indexing (ChromaDB) ===")
    phase3_embedder.run()
    print("Ingestion complete.")


if __name__ == "__main__":
    main()
