# PRD — HDFC Mutual Fund FAQ Assistant (Groww corpus)

| | |
|---|---|
| **Product** | Facts-only FAQ assistant for HDFC Mutual Fund schemes |
| **Platform reference** | Groww — https://groww.in/ |
| **AMC** | HDFC Mutual Fund |
| **Type** | Demo / working prototype (RAG) |
| **Live demo** | https://rag-bot-661s.onrender.com |
| **Code** | https://github.com/PiyushSaini231/RAG-Bot |
| **LLM** | Groq (default, `qwen/qwen3.8-27b`); Mistral AI and Google Gemini supported via `LLM_PROVIDER` |
| **Embeddings** | `all-MiniLM-L6-v2` (ONNX build bundled with ChromaDB; no PyTorch) |
| **Vector DB** | ChromaDB (local, persistent) |

---

## 1. Problem

Retail investors and support/content teams repeatedly ask the same factual questions about mutual fund schemes: expense ratio, exit load, minimum SIP, ELSS lock-in, riskometer, benchmark, how to get statements. Answers are spread across pages, and generic chatbots tend to drift into opinions or return figures without a source.

## 2. Goal

A small assistant that answers **factual** scheme questions **only from a fixed set of public pages**, with **one source link in every answer**, and **never gives investment advice**.

### Who it helps
- **Retail users** comparing scheme facts.
- **Support / content teams** answering repetitive MF questions.

### Non-goals
- Investment advice, recommendations, buy/sell/hold, portfolio allocation.
- Computing, comparing or projecting returns (performance claims).
- Accessing user accounts, transactions or any personal data.
- Crawling beyond the 5 approved URLs.

## 3. Corpus (scope)

Only these 5 pages are loaded. **Internal links on these pages are not followed.**

| # | Page | URL |
|---|---|---|
| 1 | AMC overview — HDFC Mutual Fund | https://groww.in/mutual-funds/amc/hdfc-mutual-funds |
| 2 | Large Cap — HDFC Large Cap Fund Direct Growth | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| 3 | Flexi Cap — HDFC Flexi Cap Direct Plan Growth | https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth |
| 4 | ELSS — HDFC ELSS Tax Saver Fund Direct Plan Growth | https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth |
| 5 | Mid Cap — HDFC Mid Cap Fund Direct Growth | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |

## 4. Functional requirements

| ID | Requirement |
|---|---|
| F1 | Answer factual queries: expense ratio, exit load, minimum SIP / lumpsum, ELSS lock-in, riskometer, benchmark, fund manager, AUM, launch date, category, AMC facts. |
| F2 | **Every** answer shows exactly **one** clear citation link (one of the 5 corpus URLs, or the educational/factsheet link on refusals). |
| F3 | Answers are **≤ 3 sentences**. |
| F4 | Every answer ends with **"Last updated from sources: <date>"** (date the corpus was fetched). |
| F5 | Opinion / portfolio questions ("Should I buy/sell?", "Which is best?") are **politely refused** with a facts-only message and an **educational link**. |
| F6 | Performance questions (returns, CAGR, "which performed better") are **not computed or compared**; the assistant links to the **official factsheet**. |
| F7 | If the answer is not in the corpus (e.g. capital-gains statement steps, if absent from the pages), the assistant says so and links the closest relevant corpus page — it never invents. |
| F8 | PII (PAN, Aadhaar, account numbers, OTPs, emails, phone numbers) is **detected and rejected before** any processing; it is never stored, logged, embedded or sent to the LLM. |

## 5. UI requirements

- Chat layout similar to Claude / ChatGPT: conversation on top, **input box pinned at the bottom**.
- Professional, Groww-like visual language (clean white, Groww green accent, rounded cards).
- **Welcome line** + **3 example question chips**.
- Note visible on welcome screen and near the input: **"Facts-only. No investment advice."**
- Disclaimer snippet in the UI footer.
- Each answer renders a source chip (page title + link) and the "Last updated" line.
- Refusals are visually distinct (amber info style).

### Disclaimer snippet (used in UI)
> Facts-only. No investment advice. Answers are drawn solely from public Groww scheme pages for HDFC Mutual Fund and may not reflect the latest changes. Mutual fund investments are subject to market risks; read all scheme-related documents carefully. Please do not share PAN, Aadhaar, account numbers, OTPs, email or phone numbers.

## 6. Key constraints

1. **Public sources only** — the 5 URLs above; no back-end screenshots, no third-party blogs.
2. **No PII** — blocked at the API boundary; nothing persisted; questions are not logged.
3. **No performance claims** — return fields are deliberately **excluded at loading time**, so they can never reach the LLM.
4. **Clarity & transparency** — ≤3 sentences, one link, last-updated date.

## 7. RAG pipeline (each stage is its own implementation phase)

| Phase | Stage | Module |
|---|---|---|
| 1 | **Loading** | `app/rag/phase1_loader.py` |
| 2 | **Chunking** | `app/rag/phase2_chunker.py` |
| 3 | **Embedding + Indexing** | `app/rag/phase3_embedder.py` |
| 4 | **Retrieval** | `app/rag/phase4_retriever.py` |
| 5 | **Generation** (Groq / Mistral / Gemini) | `app/rag/phase5_generator.py` |
| — | Guardrails (PII / advice / performance) | `app/rag/guardrails.py` |

Details: see [architecture.md](architecture.md) and [implementation.md](implementation.md).

## 8. Example interactions

| User | Expected behaviour |
|---|---|
| "What is the expense ratio of HDFC Mid Cap Fund?" | 1–2 sentence factual answer + Mid Cap page link + last updated. |
| "What is the lock-in for HDFC ELSS?" | "3 years" + ELSS page link. |
| "Minimum SIP for HDFC Flexi Cap?" | Amount + Flexi Cap page link. |
| "Exit load of HDFC Large Cap?" | Exit load text + Large Cap page link. |
| "Riskometer and benchmark of ELSS?" | Risk level + benchmark + ELSS page link. |
| "Should I buy HDFC Mid Cap now?" | Polite refusal + educational link (SEBI investor site). |
| "Which fund gave better returns?" | No computation; link to official factsheet. |
| "My PAN is ABCDE1234F, …" | Rejected: "Please don't share personal information." Nothing stored. |

## 9. Success criteria (demo)

- 100% of answers have exactly one link and the last-updated line.
- 0 advice or return figures in answers on the test set.
- 100% of PII test inputs blocked before reaching retrieval/LLM.
- Correct facts for the 8 core question types across all 4 schemes.

## 10. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Source page layout changes | Loader reads the page's embedded structured data first, with visible-text fallback. |
| LLM hallucination | Strict grounding prompt, low temperature, ≤3-sentence enforcement, citation picked from retrieved chunk metadata (not LLM-generated URL). |
| Stale data | "Last updated from sources" shown; re-run `python -m scripts.ingest` to refresh. |
| Missing topic (e.g., statements) | Honest "not found in sources" response + link. Add URLs in `app/config.py` if scope expands. |
