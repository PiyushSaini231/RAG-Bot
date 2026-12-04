"""Central configuration for the HDFC MF FAQ Assistant.

Secrets (GEMINI_API_KEY) come from the environment / .env file only.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

# ---------------------------------------------------------------------------
# Corpus — ONLY these pages are loaded. Internal links are never followed.
# ---------------------------------------------------------------------------
SOURCE_PAGES: list[dict] = [
    {
        "doc_id": "amc",
        "page_type": "amc",
        "title": "HDFC Mutual Fund — AMC overview",
        "url": "https://groww.in/mutual-funds/amc/hdfc-mutual-funds",
    },
    {
        "doc_id": "large_cap",
        "page_type": "scheme",
        "title": "HDFC Large Cap Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
    },
    {
        "doc_id": "flexi_cap",
        "page_type": "scheme",
        "title": "HDFC Flexi Cap Direct Plan Growth",
        "url": "https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth",
    },
    {
        "doc_id": "elss",
        "page_type": "scheme",
        "title": "HDFC ELSS Tax Saver Fund Direct Plan Growth",
        "url": "https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth",
    },
    {
        "doc_id": "mid_cap",
        "page_type": "scheme",
        "title": "HDFC Mid Cap Fund Direct Growth",
        "url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
    },
]

# Aliases used by Phase 4 to detect which scheme a question is about.
# Order matters only for readability; matching is done on all of them.
SCHEME_ALIASES: dict[str, list[str]] = {
    "large_cap": ["large cap", "largecap", "large-cap", "top 100", "top 200", "top100", "bluechip"],
    "flexi_cap": ["flexi cap", "flexicap", "flexi-cap", "flexi", "equity fund", "hdfc equity"],
    "elss": ["elss", "tax saver", "taxsaver", "tax-saver", "tax saving", "80c"],
    "mid_cap": ["mid cap", "midcap", "mid-cap", "mid cap opportunities", "midcap opportunities"],
}

# Human-friendly synonyms prefixed to every fact card (helps embedding match).
SCHEME_SYNONYMS: dict[str, str] = {
    "large_cap": "large cap fund, formerly HDFC Top 100 / Top 200",
    "flexi_cap": "flexi cap fund, formerly HDFC Equity Fund",
    "elss": "ELSS tax saver fund, Section 80C",
    "mid_cap": "mid cap fund, HDFC Mid-Cap Opportunities",
}

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CHUNKS_FILE = DATA_DIR / "chunks.jsonl"
CHROMA_DIR = DATA_DIR / "chroma"
MODELS_DIR = DATA_DIR / "models"

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
EMBEDDING_MODEL = "all-MiniLM-L6-v2 (ONNX, via ChromaDB)"
CHROMA_COLLECTION = "hdfc_mf_faq"

# LLM provider: "groq", "mistral" or "gemini". Only the chosen provider's key is needed.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip()
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b").strip()

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "").strip()
MISTRAL_API_URL = "https://api.mistral.ai/v1/chat/completions"
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest").strip()
MISTRAL_FALLBACK_MODEL = os.getenv("MISTRAL_FALLBACK_MODEL", "ministral-8b-latest").strip()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()

if LLM_PROVIDER == "gemini":
    LLM_API_KEY, LLM_MODEL, LLM_FALLBACK_MODEL = GEMINI_API_KEY, GEMINI_MODEL, GEMINI_FALLBACK_MODEL
elif LLM_PROVIDER == "mistral":
    LLM_API_KEY, LLM_MODEL, LLM_FALLBACK_MODEL = MISTRAL_API_KEY, MISTRAL_MODEL, MISTRAL_FALLBACK_MODEL
else:
    LLM_PROVIDER = "groq"
    LLM_API_KEY, LLM_MODEL, LLM_FALLBACK_MODEL = GROQ_API_KEY, GROQ_MODEL, GROQ_FALLBACK_MODEL

LLM_TEMPERATURE = 0.1
LLM_RETRIES = int(os.getenv("LLM_RETRIES", "3"))


def llm_ready() -> bool:
    return bool(LLM_API_KEY)


def llm_mode() -> str:
    return LLM_PROVIDER if llm_ready() else "extractive"


# ---------------------------------------------------------------------------
# Chunking / retrieval knobs
# ---------------------------------------------------------------------------
PROSE_CHUNK_SIZE = 700
PROSE_CHUNK_OVERLAP = 100
TOP_K = 4
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.25"))
MAX_ANSWER_SENTENCES = 3
MAX_QUESTION_CHARS = 500

# ---------------------------------------------------------------------------
# Links used for refusals (official / regulator, public)
# ---------------------------------------------------------------------------
EDUCATION_LINK = {
    "title": "SEBI Investor Education (official)",
    "url": "https://investor.sebi.gov.in/",
}
FACTSHEET_LINK = {
    "title": "HDFC Mutual Fund — official factsheets",
    "url": "https://www.hdfcfund.com/mutual-funds/factsheets",
}

# ---------------------------------------------------------------------------
# UI copy
# ---------------------------------------------------------------------------
DISCLAIMER = (
    "Facts-only. No investment advice. Answers are drawn solely from public Groww scheme "
    "pages for HDFC Mutual Fund and may not reflect the latest changes. Mutual fund "
    "investments are subject to market risks; read all scheme-related documents carefully. "
    "Please do not share PAN, Aadhaar, account numbers, OTPs, email or phone numbers."
)

EXAMPLE_QUESTIONS = [
    "What is the expense ratio of HDFC Mid Cap Fund?",
    "What is the lock-in period of HDFC ELSS Tax Saver Fund?",
    "What is the minimum SIP and exit load for HDFC Flexi Cap Fund?",
]
