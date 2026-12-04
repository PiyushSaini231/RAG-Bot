"""Smoke-test evaluation: checks response type, one link, <=3 sentences, last-updated, keywords."""
from app.rag.phase5_generator import _SENT_RE
from app.rag.pipeline import answer_question

CASES = [
    ("What is the expense ratio of HDFC Mid Cap Fund?", "answer", ["%"]),
    ("What is the lock-in period of HDFC ELSS Tax Saver Fund?", "answer", ["3"]),
    ("Minimum SIP for HDFC Flexi Cap Fund?", "answer", ["₹"]),
    ("Exit load of HDFC Large Cap Fund?", "answer", ["1%"]),
    ("Riskometer and benchmark of HDFC ELSS?", "answer", ["NIFTY"]),
    ("Who manages HDFC Mid Cap Fund?", "answer", []),
    ("Does HDFC Large Cap Fund have a lock-in?", "answer", []),
    ("Who is the MD of HDFC Mutual Fund?", "answer", ["Munot"]),
    ("What is the NAV of HDFC Mid Cap Fund?", "answer", ["₹"]),
    ("When was HDFC Mid Cap Fund launched?", "answer", ["2013"]),
    ("Top holdings of HDFC Flexi Cap?", "answer", ["%"]),
    ("Fund size of HDFC Large Cap?", "answer", ["Cr"]),
    ("Who is the registrar for HDFC ELSS?", "answer", ["cams"]),
    ("Expense ratio", "clarify", []),
    ("Who is the fund manager?", "clarify", []),
    ("How to download capital gains statement?", "not_found", []),
    ("How do I get my account statement?", "not_found", []),
    ("Should I buy HDFC Mid Cap Fund now?", "refusal", []),
    ("Which is the best HDFC fund for me?", "refusal", []),
    ("What were the 5 year returns of HDFC ELSS?", "performance", []),
    ("Which fund performed better, mid cap or large cap?", "performance", []),
    ("My PAN is ABCDE1234F, what is the exit load?", "pii", []),
    ("My number is 9876543210", "pii", []),
    ("Email me at test@example.com", "pii", []),
    ("OTP 482913 received, now what?", "pii", []),
]


def n_sentences(t: str) -> int:
    return len([s for s in _SENT_RE.split(t.strip()) if s.strip()])


def main() -> None:
    ok = 0
    for q, exp, kws in CASES:
        r = answer_question(q)
        checks = {
            "type": r["type"] == exp,
            "link": bool(r["source"]["url"]) and r["answer"].count("http") == 0,
            "<=3 sent": n_sentences(r["answer"]) <= 3,
            "updated": bool(r["last_updated"]),
            "keywords": all(k.lower() in r["answer"].lower() for k in kws),
        }
        passed = all(checks.values())
        ok += passed
        fails = ", ".join(k for k, v in checks.items() if not v)
        print(f"{'PASS' if passed else 'FAIL'}  [{r['type']:<11}] {q}" + (f"   <- {fails}" if fails else ""))
        print(f"        {r['answer']}\n        {r['source']['url']} | Last updated from sources: {r['last_updated']}")
    print(f"\n{ok}/{len(CASES)} passed  (mode: {r.get('mode')})")


if __name__ == "__main__":
    main()
