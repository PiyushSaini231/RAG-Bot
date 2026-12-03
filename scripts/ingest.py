"""Run the offline ingestion pipeline: Phase 1 (Loading) -> Phase 2 (Chunking) -> Phase 3 (Embedding)."""
from app.rag import phase1_loader, phase2_chunker, phase3_embedder


def main() -> None:
    print("=== Phase 1: Loading ===")
    phase1_loader.run()
    print("=== Phase 2: Chunking ===")
    phase2_chunker.run()
    print("=== Phase 3: Embedding + Indexing (ChromaDB) ===")
    phase3_embedder.run()
    print("Ingestion complete.")


if __name__ == "__main__":
    main()
