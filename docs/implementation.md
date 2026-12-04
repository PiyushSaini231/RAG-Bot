# Implementation Plan — HDFC MF FAQ Assistant

Each RAG stage is a separate, independently runnable phase. Every phase module has a `__main__` block so it can be demoed on its own.

---

## Phase 0 — Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your GROQ_API_KEY in .env (or use LLM_PROVIDER=mistral / gemini with that key)
```

Config lives in `app/config.py` (URLs, model names, thresholds, refusal links, disclaimer). Secrets live only in `.env`.

---

## Phase 1 — Loading (`app/rag/phase1_loader.py`)

**Goal:** fetch exactly the 5 approved URLs and store clean, whitelisted facts.

Steps
1. For each entry in `SOURCE_PAGES`, `GET` the URL once (browser-like User-Agent, 20s timeout). No link following.
2. Parse `<script id="__NEXT_DATA__">` → `props.pageProps`.
3. Scheme pages → `mfServerSideData`; keep only whitelisted keys:
   `scheme_name, fund_house, category, sub_category, expense_ratio, exit_load, min_sip_investment, min_investment_amount, mini_additional_investment, lock_in, return_stats[0].risk (riskometer label only), benchmark_name, fund_manager, fund_manager_details[].person_name, aum, nav_date, launch_date, stamp_duty, description, plan_type, scheme_type`.
4. AMC page → `amcMainPageData[1].contentList` (prose sections) + `key_information` (setup date, sponsor, trustee, MD/CEO, CIO, total AUM, etc.).
5. Fallback: if `__NEXT_DATA__` is missing, store visible page text (`<script>/<style>` removed) as one section.
6. Write `data/raw/<doc_id>.json` with `fetched_at` (ISO date).

**Performance fields are never extracted** (returns, stats, analysis, holdings, peer comparison).

Run alone: `python -m app.rag.phase1_loader`

---

## Phase 2 — Chunking (`app/rag/phase2_chunker.py`)

**Strategy: hybrid fact-card + recursive.**

| Source | Method | Example chunk |
|---|---|---|
| Scheme structured facts | 1 card per topic per scheme | "HDFC ELSS Tax Saver Fund Direct Plan Growth (ELSS, tax saver) — Lock-in: This ELSS scheme has a lock-in period of 3 years…" |
| AMC prose sections | Recursive split, ~700 chars, 100 overlap | "HDFC Mutual Fund — How to invest in HDFC Mutual Funds? …" |

Topics per scheme: `costs`, `exit_load`, `investment_limits`, `lock_in`, `risk_benchmark`, `fund_manager`, `overview`, `tax_stamp_duty`, `objective`.

Output: `data/chunks.jsonl`, one `{id, text, metadata}` per line.

Run alone: `python -m app.rag.phase2_chunker`

---

## Phase 3 — Embedding + Indexing (`app/rag/phase3_embedder.py`)

1. Load `all-MiniLM-L6-v2` via ChromaDB's ONNX build (`onnxruntime`, no PyTorch), cached as a singleton; model files live in `data/models/`.
2. Encode chunk texts (`normalize_embeddings=True`, batch 32).
3. Drop & recreate Chroma collection `hdfc_mf_faq` (`hnsw:space=cosine`) at `data/chroma/`.
4. `collection.add(ids, embeddings, documents, metadatas)`.

Run alone: `python -m app.rag.phase3_embedder`
Run phases 1→3 together: `python -m scripts.ingest`

---

## Phase 4 — Retrieval (`app/rag/phase4_retriever.py`)

1. `detect_scheme(query)` via alias table (e.g. `"flexi" | "equity fund"` → Flexi Cap).
2. Embed query; `collection.query(n_results=TOP_K, where={"scheme": s} if s else None)`.
3. Convert distance → similarity; return `RetrievedChunk(text, metadata, score)` list.
4. `MIN_SIMILARITY` (default 0.25) gate → "not found".

Run alone: `python -m app.rag.phase4_retriever "exit load of mid cap"`

---

## Phase 5 — Generation (`app/rag/phase5_generator.py`)

1. Build numbered context `[1] … [k]` from retrieved chunks.
2. Call the LLM chosen by `LLM_PROVIDER`: **Groq** (default, `qwen/qwen3.8-27b`) or **Mistral** (`mistral-small-latest`), both chat completions over HTTPS with `response_format={"type":"json_object"}`) or **Gemini** (`google-genai`, `response_mime_type="application/json"`). `temperature=0.1`. Transient errors (429/5xx) retry 3x, then a backup model is tried once.
3. Parse `{answer, source_id, found}`. Citation = chunk `source_id` → its `url/title`.
4. Enforce ≤3 sentences. Strip any URLs the model wrote.
5. If no API key → extractive fallback (first sentences of top chunk).

Run alone: `python -m app.rag.phase5_generator "lock in for elss"`

---

## Guardrails (`app/rag/guardrails.py`)

| Check | Detection | Response |
|---|---|---|
| PII | Regex: PAN `[A-Z]{5}\d{4}[A-Z]`, Aadhaar 12 digits, phone `(+91)?[6-9]\d{9}`, email, OTP keyword + digits, 9–18 digit account numbers | Reject, nothing stored |
| Advice | Phrases: should I, buy/sell/hold, recommend, best/better fund, worth investing, portfolio, allocate, switch… | Polite facts-only refusal + SEBI investor education link |
| Performance | returns, CAGR, performance, outperform, "how much will I earn"… | No computation; official factsheet link |

---

## Phase 6 — API & UI

- `app/server.py`: FastAPI. `POST /api/chat`, `GET /api/meta`, `GET /api/health`, static files at `/`.
- Input validation: max 500 chars, empty rejected.
- `app/static/`: Claude/ChatGPT-like layout — sidebar (corpus list + disclaimer), message list, bottom composer, welcome screen with 3 example chips and "Facts-only. No investment advice." note.

Run: `./run.sh` → http://localhost:8000

---

## Phase 7 — Evaluation

`python -m scripts.eval` runs a fixed question set (facts, refusals, PII, performance) and checks: one link present, ≤3 sentences, correct response `type`, expected keywords.

---

## Refresh / extend

- Refresh data: `python -m scripts.ingest` (updates "Last updated from sources").
- Add a scheme: add an entry to `SOURCE_PAGES` and an alias list in `SCHEME_ALIASES` (`app/config.py`), then re-ingest.
- Change LLM: set `LLM_PROVIDER` (`groq` | `mistral` | `gemini`) and `GROQ_MODEL` / `MISTRAL_MODEL` / `GEMINI_MODEL` in `.env`.
