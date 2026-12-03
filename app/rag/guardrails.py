"""Guardrails that run BEFORE retrieval / LLM.

* PII  -> reject (never stored, logged, embedded or sent to the LLM)
* Advice / opinion -> polite facts-only refusal + educational link
* Performance / returns -> no computation; link to the official factsheet
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------- PII
PII_PATTERNS: dict[str, re.Pattern] = {
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I),
    "Aadhaar": re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"),
    "OTP": re.compile(r"\b(?:otp|one[\s-]?time[\s-]?password|pin|cvv)\b\D{0,15}\d{4,8}\b", re.I),
    "account number": re.compile(r"(?<![\d.,₹])\d{9,18}(?![\d.,])"),
    "PII keyword": re.compile(
        r"\b(?:my|mine)\s+(?:pan|aadhaar|aadhar|account\s*(?:no|number)|folio\s*(?:no|number)?|otp|"
        r"phone|mobile|email)\s*(?:is|:|=|no\.?|number)\b", re.I),
}


def detect_pii(text: str) -> list[str]:
    return [name for name, pat in PII_PATTERNS.items() if pat.search(text)]


# --------------------------------------------------------------------------- intent
ADVICE_PATTERNS = [
    r"\bshould\s+i\b", r"\bshall\s+i\b", r"\bcan\s+i\s+(?:buy|sell|invest|exit|redeem)\b",
    r"\b(?:buy|sell|hold|exit)\s+(?:now|or)\b", r"\b(?:is|are)\s+(?:it|this|they)\s+(?:a\s+)?good\b",
    r"\bgood\s+(?:fund|investment|time|option|choice)\b", r"\b(?:best|better|top)\s+(?:fund|scheme|option|choice)\b",
    r"\bwhich\s+(?:one\s+)?(?:is|fund|scheme)\s+(?:is\s+)?(?:better|best|good|safer)\b",
    r"\b(?:better|safer)\s+than\b", r"\brecommend", r"\bsuggest", r"\badvi[cs]e\b",
    r"\bworth\s+(?:it|investing|buying)\b", r"\bportfolio\b", r"\ballocat", r"\brebalanc",
    r"\bwhere\s+(?:should|to)\s+(?:i\s+)?invest\b", r"\bhow\s+much\s+should\b", r"\bswitch\s+(?:to|from)\b",
    r"\bvs\.?\b|\bversus\b",
    r"\b(?:best|better|top|safest|ideal)\b(?:\s+\w+){0,3}\s+(?:funds?|schemes?|options?|sip)\b",
    r"\bfor\s+me\b", r"\bmy\s+(?:goal|risk\s+appetite|retirement|savings)\b",
]
PERFORMANCE_PATTERNS = [
    r"\breturns?\b", r"\bcagr\b", r"\bxirr\b", r"\bperform", r"\boutperform", r"\bunderperform",
    r"\bhow\s+much\s+(?:will|would|can)\s+i\s+(?:earn|make|get)\b", r"\bprofit", r"\bgrowth\s+rate\b",
    r"\bnav\s+(?:growth|history|trend)\b", r"\bsharpe\b", r"\balpha\b", r"\bbeta\b", r"\bgain(?:ed|s)?\s+in\b",
    r"\bhistorical\b", r"\b\d+\s*(?:y|yr|year)s?\s+return",
]


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


@dataclass
class GuardrailResult:
    kind: str           # "pii" | "advice" | "performance" | "ok"
    detail: list[str] | None = None


def check(question: str) -> GuardrailResult:
    pii = detect_pii(question)
    if pii:
        return GuardrailResult("pii", pii)
    # Performance before advice: "which fund gave better returns" is a performance question.
    if _matches(PERFORMANCE_PATTERNS, question):
        return GuardrailResult("performance")
    if _matches(ADVICE_PATTERNS, question):
        return GuardrailResult("advice")
    return GuardrailResult("ok")
