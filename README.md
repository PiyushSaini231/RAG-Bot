# HDFC Mutual Fund FAQ Assistant (RAG)

**Live demo:** https://rag-bot-661s.onrender.com  (free hosting: the first visit after a pause can take 30–60 seconds to wake up)

A facts-only FAQ chatbot for HDFC Mutual Fund schemes. It answers from **5 public Groww pages only**, gives **one source link per answer**, keeps answers to **3 sentences or fewer**, and **never gives investment advice**.

- **Docs:** [PRD](docs/prd.md) · [Architecture](docs/architecture.md) · [Implementation plan](docs/implementation.md) · [Submission document (PDF)](deliverables/HDFC_MF_FAQ_Assistant_Submission.pdf)
- **Stack:** all-MiniLM-L6-v2 embeddings · ChromaDB · Groq (default), Mistral AI or Google Gemini · FastAPI · vanilla HTML/CSS/JS UI

## Quick start

1. Add your Groq key (get one at https://console.groq.com/keys) to `.env`:
   ```
   LLM_PROVIDER=groq
   GROQ_API_KEY=your-key-here
   ```
   To use another provider, set `LLM_PROVIDER=mistral` + `MISTRAL_API_KEY=...`, or `LLM_PROVIDER=gemini` + `GEMINI_API_KEY=...`.
2. Run:
   ```bash
   ./run.sh
   ```
3. Open http://localhost:8000

`run.sh` creates the virtualenv, installs dependencies, builds the index on first run, and starts the server.
**Without a key** the app still works in *offline mode*: it answers with the exact text of the best-matching fact (no LLM call), and the top bar says so.

## RAG pipeline: one module per stage

| Phase | Stage | File | Run alone |
|---|---|---|---|
| 1 | Loading | `app/rag/phase1_loader.py` | `python -m app.rag.phase1_loader` |
| 2 | Chunking | `app/rag/phase2_chunker.py` | `python -m app.rag.phase2_chunker` |
| 3 | Embedding + ChromaDB | `app/rag/phase3_embedder.py` | `python -m app.rag.phase3_embedder` |
| 4 | Retrieval | `app/rag/phase4_retriever.py` | `python -m app.rag.phase4_retriever "exit load of mid cap"` |
| 5 | Generation (Groq / Mistral / Gemini) | `app/rag/phase5_generator.py` | `python -m app.rag.phase5_generator "ELSS lock-in?"` |
| — | Guardrails | `app/rag/guardrails.py` | — |
| — | Orchestrator | `app/rag/pipeline.py` | `python -m app.rag.pipeline "Minimum SIP for flexi cap?"` |

Run `source .venv/bin/activate` before the commands above.

- **Refresh data** (re-fetch the 5 pages and rebuild the index): `python -m scripts.ingest` or `REINGEST=1 ./run.sh`. Commit the updated `data/raw/` so deploys pick it up.
- **Evaluate:** `python -m scripts.eval` (25 checks: facts, clarifying questions, not-found cases, refusals, performance questions, PII)

## Behaviour

| Question type | Response |
|---|---|
| Factual (expense ratio, exit load, min SIP, lock-in, riskometer, benchmark, fund manager, AUM, AMC info) | ≤3 sentences, scheme page link, "Last updated from sources" |
| Advice ("Should I buy…", "best fund for me") | Polite refusal + SEBI investor-education link |
| Performance ("returns", "which performed better") | No numbers; link to the official HDFC MF factsheets |
| PII (PAN, Aadhaar, phone, email, OTP, account no.) | Blocked in the browser **and** on the server; never stored or logged |
| Not in the sources | Says so honestly and links the closest source page |

## Deploy to Render

The repo includes a [render.yaml](render.yaml) blueprint (free plan).

1. In Render: **New → Blueprint**, connect GitHub and pick this repo.
2. When asked, paste your **GROQ_API_KEY** (it's stored as a Render secret, never in the repo).
3. Click **Apply**. The build installs dependencies and builds the ChromaDB index from the saved pages in `data/raw/` (no scraping at deploy time). First deploy takes a few minutes.

Free Render services sleep after about 15 minutes without traffic, so the first request after a pause can take 30–60 seconds.

## Notes

- Only the 5 URLs in `app/config.py → SOURCE_PAGES` are fetched. Links on those pages are never followed.
- Return and performance figures are left out when the pages are loaded, so the model never sees them.
- The 5 pages don't explain how to download a capital-gains statement, so the bot says it can't find that. To cover it, add an official help URL to `SOURCE_PAGES` and re-ingest.
- Switch provider with `LLM_PROVIDER` (`groq`, `mistral` or `gemini`) and change models with `GROQ_MODEL` (default `qwen/qwen3.8-27b`), `MISTRAL_MODEL` (default `mistral-small-latest`) or `GEMINI_MODEL` (default `gemini-2.5-flash`). Restart the server after editing `.env`.
- Overloaded or rate-limited calls are retried 3 times, then tried once on a backup model (`GROQ_FALLBACK_MODEL` / `MISTRAL_FALLBACK_MODEL` / `GEMINI_FALLBACK_MODEL`).
