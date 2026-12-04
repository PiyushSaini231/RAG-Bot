# Architecture — HDFC MF FAQ Assistant

## 1. High-level view

```
                        ┌──────────────────────── OFFLINE: INGESTION (scripts/ingest.py) ───────────────────────┐
                        │                                                                                        │
  5 Groww URLs ───────► │  PHASE 1  LOADING      →  PHASE 2  CHUNKING   →  PHASE 3  EMBEDDING + INDEXING         │
  (app/config.py)       │  phase1_loader.py         phase2_chunker.py      phase3_embedder.py                    │
                        │  data/raw/*.json          data/chunks.jsonl      data/chroma/  (ChromaDB, cosine)      │
                        └────────────────────────────────────────────────────────────────────────────────────────┘

                        ┌──────────────────────── ONLINE: QUERY (app/server.py → app/rag/pipeline.py) ───────────┐
                        │                                                                                        │
  Browser UI ──POST───► │  GUARDRAILS (pre)  →  PHASE 4  RETRIEVAL   →  PHASE 5  GENERATION  →  POST-PROCESS      │
  /api/chat             │  guardrails.py        phase4_retriever.py     phase5_generator.py     ≤3 sentences,     │
                        │  PII / advice /       MiniLM query embed      Groq/Mistral/Gemini     1 citation,       │
                        │  performance          + Chroma top-k          JSON answer             last-updated      │
                        └────────────────────────────────────────────────────────────────────────────────────────┘
```

## 2. Components

| Layer | Tech | Responsibility |
|---|---|---|
| UI | Vanilla HTML/CSS/JS (`app/static/`) | Chat layout, welcome screen, example chips, source chips, disclaimer. No build step. |
| API | FastAPI + Uvicorn (`app/server.py`) | `POST /api/chat`, `GET /api/meta`, `GET /api/health`, serves static UI. Stateless; no question logging. |
| Orchestrator | `app/rag/pipeline.py` | Runs guardrails → retrieval → generation → formatting. |
| Guardrails | `app/rag/guardrails.py` | Regex + keyword classifiers for PII, advice, performance. |
| Phase 1 | `requests` + `BeautifulSoup` | Fetch only the 5 URLs; extract Next.js `__NEXT_DATA__` structured fields; drop performance fields. |
| Phase 2 | Custom chunker | "Fact-card" chunks for structured data + recursive splitter for prose. |
| Phase 3 | `chromadb` (+ `onnxruntime`) | all-MiniLM-L6-v2 via ChromaDB's ONNX build (384-d, L2-normalized, no PyTorch), persistent Chroma collection with cosine distance. |
| Phase 4 | Chroma query | Scheme-aware metadata filtering + top-k similarity, relevance threshold. |
| Phase 5 | Groq & Mistral (OpenAI-compatible HTTPS) / `google-genai` | LLM call (provider set by `LLM_PROVIDER`) with strict system prompt, JSON output, temperature 0.1, retries + backup model. |

## 3. Phase design

### Phase 1 — Loading
- Input: `SOURCE_PAGES` in `app/config.py` (exactly the 5 URLs). **No link following.**
- Groww pages are server-rendered Next.js; each page embeds a `__NEXT_DATA__` JSON blob containing the same facts shown on screen. We parse that (robust, precise) and keep a visible-text fallback.
- **Whitelisted fields only** (expense ratio, exit load, min SIP, lock-in, risk, benchmark, fund manager, AUM, NAV date, category, launch date, stamp duty, AMC key info, AMC prose sections).
- **Excluded by design:** all return/stat fields (`return_stats` returns, `stats`, `sip_return`, `simple_return`, `analysis`, `peerComparison`, holdings) → enforces "no performance claims" at the data layer.
- Output: `data/raw/<doc_id>.json` = `{doc_id, url, title, page_type, fetched_at, facts{}, sections[]}`.

### Phase 2 — Chunking (strategy chosen: hybrid "fact-card" + recursive)
Mutual-fund FAQs are short lookups of a single attribute, so a naive fixed-size split would mix unrelated attributes and dilute embeddings. We use:

1. **Fact-card chunks** (structured data): one chunk per *topic* per scheme — `costs` (expense ratio), `exit_load`, `investment_limits` (min SIP / lumpsum / additional), `lock_in`, `risk_benchmark` (riskometer + benchmark), `fund_manager`, `overview` (category, AUM, launch, NAV date), `tax_stamp_duty`. Every card is written as natural-language sentences **prefixed with the full scheme name and synonyms** (e.g. "HDFC Flexi Cap Fund (formerly HDFC Equity Fund)") so queries match the right scheme.
2. **Recursive prose chunks** (AMC page sections): split on paragraphs → sentences, target ~700 chars, 100-char overlap.

Each chunk carries metadata: `chunk_id, doc_id, url, title, scheme, topic, fetched_at`.

### Phase 3 — Embedding + Indexing
- Model: `all-MiniLM-L6-v2`, ONNX build shipped with ChromaDB (`ONNXMiniLM_L6_V2`), vectors L2-normalized. Model files cached in `data/models/`. Chosen over `sentence-transformers` to avoid PyTorch (~1.3 GB smaller, low RAM) so it runs on small hosts like Render's free tier.
- ChromaDB `PersistentClient(path=data/chroma)`, collection `hdfc_mf_faq`, `hnsw:space=cosine`.
- Idempotent: collection is dropped & rebuilt on every ingest.

### Phase 4 — Retrieval
1. Embed query with the same model.
2. **Scheme detection**: alias match on the query ("mid cap", "elss", "tax saver", "flexi", "equity fund", "large cap", "top 100"). If one scheme is detected → Chroma `where={"scheme": ...}` filter.
3. Top-k = 4, cosine similarity = `1 − distance`.
4. If best similarity < `MIN_SIMILARITY` → "not in sources" path.

### Phase 5 — Generation
- Provider from `LLM_PROVIDER`: Groq (`GROQ_MODEL`, default `qwen/qwen3.8-27b`), Mistral (`MISTRAL_MODEL`, default `mistral-small-latest`) or Gemini (`GEMINI_MODEL`, default `gemini-2.5-flash`), temperature 0.1.
- System prompt: answer only from context, ≤3 sentences, no advice, no returns, say "not available" if missing.
- Output forced to JSON: `{"answer": str, "source_id": int, "found": bool}`.
- **Citation URL is taken from the chunk metadata selected by `source_id`**, never typed by the LLM → no fabricated links.
- **No-key fallback:** if the selected provider's API key is unset, an extractive answer (top chunk sentences) is returned so the demo still works.

### Post-processing
- Trim to ≤3 sentences; append `Last updated from sources: <fetched date>`; attach exactly one link.

## 4. Guardrail flow

```
question
  │
  ├─ PII detected?            → reject: "Please don't share personal info" (+ SEBI investor link). Not logged/stored.
  ├─ Advice / opinion?        → polite refusal + educational link (SEBI investor education).
  ├─ Performance / returns?   → no computation; link to official HDFC MF factsheet page.
  └─ otherwise                → Retrieval → Generation
```

## 5. API contract

`POST /api/chat`
```json
// request
{ "question": "What is the exit load of HDFC Mid Cap Fund?" }
// response
{
  "type": "answer",            // answer | refusal | performance | pii | not_found | error
  "answer": "HDFC Mid Cap Fund Direct Growth has an exit load of 1% if redeemed within 1 year.",
  "source": { "title": "HDFC Mid Cap Fund Direct Growth", "url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth" },
  "last_updated": "02 Dec 2026",
  "mode": "groq"               // groq | mistral | gemini | extractive
}
```

`GET /api/meta` → corpus list, last updated date, example questions, disclaimer, LLM mode.

## 6. Data & privacy

- No database of users or chats. Conversation lives only in the browser tab.
- PII check runs before anything else; flagged text is never logged, embedded or sent to the LLM.
- Server logs record only response `type`, not the question.

## 7. Directory layout

```
RAG'/
├── docs/                prd.md · architecture.md · implementation.md
├── app/
│   ├── config.py        URLs, model names, thresholds, links, disclaimer
│   ├── server.py        FastAPI app
│   ├── rag/
│   │   ├── phase1_loader.py
│   │   ├── phase2_chunker.py
│   │   ├── phase3_embedder.py
│   │   ├── phase4_retriever.py
│   │   ├── phase5_generator.py
│   │   ├── guardrails.py
│   │   └── pipeline.py
│   └── static/          index.html · styles.css · app.js
├── scripts/
│   ├── ingest.py        runs Phase 1 → 2 → 3
│   └── eval.py          smoke-test question set
├── data/                raw/ · chunks.jsonl · chroma/   (generated)
├── .env.example · requirements.txt · run.sh · README.md
```
