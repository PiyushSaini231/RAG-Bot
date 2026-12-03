"""PHASE 2 — CHUNKING

Strategy: hybrid "fact-card" + recursive prose splitting.

* Scheme pages -> one small natural-language "fact card" per topic per scheme
  (costs, exit load, investment limits, lock-in, riskometer & benchmark, ...).
  FAQ questions target a single attribute, so one-topic chunks give sharp embeddings
  and precise citations. Every card starts with the full scheme name + synonyms so the
  retriever can match "flexi cap" / "equity fund" / "tax saver" style queries.
* AMC prose sections -> recursive split (paragraph -> sentence) at ~700 chars with
  100-char overlap.
"""
from __future__ import annotations

import json
import re

from app import config
from app.rag.phase1_loader import read_raw


# --------------------------------------------------------------------------- formatting
def _inr(v) -> str | None:
    if v in (None, "", 0):
        return None
    try:
        n = float(v)
        return f"₹{int(n):,}" if n.is_integer() else f"₹{n:,.2f}"
    except (TypeError, ValueError):
        return str(v)


def _join(items) -> str:
    items = [i for i in (items or []) if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# --------------------------------------------------------------------------- fact cards
def scheme_cards(doc: dict) -> list[tuple[str, str]]:
    f = doc["facts"]
    name = f.get("scheme_name") or doc["title"]
    syn = config.SCHEME_SYNONYMS.get(doc["doc_id"], "")
    head = f"{name} ({syn})" if syn else name
    cards: list[tuple[str, str]] = []

    if f.get("expense_ratio") not in (None, ""):
        cards.append(("costs", f"{head} — Expense ratio: The expense ratio (total expense ratio, "
                      f"TER, annual fund management cost) of {name} is {f['expense_ratio']}%."))

    if f.get("exit_load"):
        el = f["exit_load"].strip().rstrip(".")
        txt = (f"{name} has no exit load (Nil)." if el.lower() in ("nil", "0", "none")
               else f"The exit load of {name} is: {el}.")
        cards.append(("exit_load", f"{head} — Exit load (redemption charge): {txt}"))

    lim = []
    if _inr(f.get("min_sip_investment")):
        lim.append(f"the minimum SIP (systematic investment plan) amount is {_inr(f['min_sip_investment'])}")
    if _inr(f.get("min_lumpsum_investment")):
        lim.append(f"the minimum lumpsum (one-time) investment is {_inr(f['min_lumpsum_investment'])}")
    if _inr(f.get("min_additional_investment")):
        lim.append(f"the minimum additional investment is {_inr(f['min_additional_investment'])}")
    if lim:
        cards.append(("investment_limits",
                      f"{head} — Minimum investment: For {name}, {_join(lim)}."))

    yrs = f.get("lock_in_years")
    if yrs:
        cards.append(("lock_in", f"{head} — Lock-in period: {name} has a mandatory lock-in period of "
                      f"{yrs} years; units cannot be redeemed before {yrs} years from allotment."))
    else:
        cards.append(("lock_in", f"{head} — Lock-in period: {name} has no lock-in period."))

    rb = []
    if f.get("riskometer"):
        rb.append(f"the riskometer (risk level) shown is '{f['riskometer']}'")
    if f.get("benchmark"):
        rb.append(f"the benchmark index is {f['benchmark']}")
    if rb:
        cards.append(("risk_benchmark", f"{head} — Riskometer and benchmark: For {name}, {_join(rb)}."))

    if f.get("fund_managers"):
        cards.append(("fund_manager", f"{head} — Fund manager: {name} is managed by "
                      f"{_join(f['fund_managers'])}."))

    cards.append(("category", f"{head} — Category and plan: {name} is a {f.get('plan_type') or ''} plan, "
                  f"{f.get('option') or ''} option scheme in the {f.get('category') or ''} category "
                  f"({f.get('sub_category') or ''}) from {f.get('fund_house') or 'HDFC Mutual Fund'}."))
    if f.get("aum_cr"):
        cards.append(("aum", f"{head} — Fund size (AUM, assets under management): The fund size of {name} "
                      f"is ₹{float(f['aum_cr']):,.2f} Cr."))
    if f.get("nav"):
        cards.append(("nav", f"{head} — NAV (net asset value, current price per unit): The NAV of {name} "
                      f"is ₹{float(f['nav']):,.2f} as of {f.get('nav_date') or 'the latest date on the page'}."))
    if f.get("launch_date"):
        cards.append(("launch_date", f"{head} — Launch date (inception, started): {name} was launched on "
                      f"{f['launch_date']}."))
    if f.get("registrar"):
        cards.append(("registrar", f"{head} — Registrar (RTA): The registrar and transfer agent of {name} "
                      f"is {f['registrar']}."))
    if f.get("top_holdings"):
        hs = [f"{h['company']} ({h['weight_pct']}%)" if h.get("weight_pct") is not None else h["company"]
              for h in f["top_holdings"][:5]]
        asof = f" as of {f['holdings_date']}" if f.get("holdings_date") else ""
        cards.append(("holdings", f"{head} — Top holdings (portfolio, stocks): The top holdings of {name}"
                      f"{asof} are {_join(hs)}."))
    if f.get("tax_note"):
        cards.append(("tax", f"{head} — Tax implication (capital gains tax): For {name}, Groww states: "
                      f"{f['tax_note']}"))

    if f.get("stamp_duty"):
        cards.append(("tax_stamp_duty", f"{head} — Stamp duty: Stamp duty on purchases of {name} is "
                      f"{f['stamp_duty']}."))

    if f.get("objective"):
        cards.append(("objective", f"{head} — Investment objective: {f['objective']}"))

    return cards


def amc_cards(doc: dict) -> list[tuple[str, str]]:
    """Split AMC key information into small topical cards (leadership, sponsor/trustee, profile)."""
    f = doc["facts"]
    if not f:
        return []
    head = "HDFC Mutual Fund (HDFC Asset Management Company, AMC)"

    def val(k):
        v = f.get(k)
        if isinstance(v, list):
            v = _join(v)
        if k == "amc_incorporation_date" and v:
            v = str(v)[:10]
        if k == "total_aum" and v:
            try:
                v = f"₹{float(v):,.2f} Cr"
            except (TypeError, ValueError):
                pass
        return v

    groups = {
        "amc_leadership": ("Leadership (MD, CEO, CIO, officers)", {
            "md": "Managing Director (MD)", "ceo": "Chief Executive Officer (CEO)",
            "cio": "Chief Investment Officer (CIO)", "compliance_officer": "Compliance officer",
            "investor_service_officer": "Investor service officer"}),
        "amc_sponsor_trustee": ("Sponsor and trustees", {
            "sponsor_name": "Sponsor", "trustee_organisation": "Trustee organisation",
            "name_of_trustee": "Trustees"}),
        "amc_profile": ("Profile", {
            "fund_house": "Fund house", "amc_incorporation_date": "Incorporation date",
            "total_aum": "Total AUM (assets under management)"}),
    }
    cards = []
    for topic, (title, labels) in groups.items():
        parts = [f"The {label} of HDFC Mutual Fund is {val(k)}." for k, label in labels.items() if val(k)]
        if parts:
            cards.append((topic, f"{head} — {title}: " + " ".join(parts)))
    return cards


# --------------------------------------------------------------------------- prose
def recursive_split(text: str, size: int, overlap: int) -> list[str]:
    """Pack whole sentences up to `size` chars; overlap = trailing sentence(s) up to `overlap` chars."""
    if len(text) <= size:
        return [text]
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if x]
    chunks: list[str] = []
    cur: list[str] = []
    for sent in sentences:
        if cur and len(" ".join(cur + [sent])) > size:
            chunks.append(" ".join(cur))
            tail: list[str] = []
            for prev in reversed(cur):  # carry whole trailing sentences as overlap
                if len(" ".join([prev] + tail)) > overlap:
                    break
                tail.insert(0, prev)
            cur = tail
        cur.append(sent)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


# --------------------------------------------------------------------------- main
def build_chunks(docs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for doc in docs:
        base = {
            "doc_id": doc["doc_id"],
            "url": doc["url"],
            "title": doc["title"],
            "scheme": doc["doc_id"] if doc["page_type"] == "scheme" else "amc",
            "fetched_at": doc["fetched_at"],
        }
        cards = scheme_cards(doc) if doc["page_type"] == "scheme" else amc_cards(doc)
        for topic, text in cards:
            out.append({"id": f"{doc['doc_id']}::{topic}", "text": text,
                        "metadata": {**base, "topic": topic}})
        for si, sec in enumerate(doc.get("sections") or []):
            prefix = f"HDFC Mutual Fund — {sec['heading']}: " if sec.get("heading") else ""
            for ci, piece in enumerate(recursive_split(sec["text"], config.PROSE_CHUNK_SIZE,
                                                       config.PROSE_CHUNK_OVERLAP)):
                out.append({"id": f"{doc['doc_id']}::sec{si}::{ci}", "text": prefix + piece,
                            "metadata": {**base, "topic": "prose"}})
    return out


def run() -> list[dict]:
    chunks = build_chunks(read_raw())
    config.CHUNKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with config.CHUNKS_FILE.open("w") as fh:
        for c in chunks:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"[Phase 2] wrote {len(chunks)} chunks -> {config.CHUNKS_FILE}")
    return chunks


def read_chunks() -> list[dict]:
    return [json.loads(line) for line in config.CHUNKS_FILE.read_text().splitlines() if line.strip()]


if __name__ == "__main__":
    for c in run():
        print(f"  {c['id']:<28} {c['text'][:110]}")
