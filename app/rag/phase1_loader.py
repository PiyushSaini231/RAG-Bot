"""PHASE 1 — LOADING

Fetches ONLY the URLs listed in config.SOURCE_PAGES (no link following), extracts a
whitelisted set of factual fields, and writes one JSON document per page to data/raw/.

Groww pages are server-rendered (Next.js) and embed the on-screen facts in a
<script id="__NEXT_DATA__"> JSON blob. We read that for precision and fall back to
visible text if it is missing.

Performance data (returns, stats, ratios, analysis, peer comparison) is deliberately
NOT extracted, so it can never reach the LLM ("no performance claims").
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from app import config

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-IN,en;q=0.9",
}


# --------------------------------------------------------------------------- helpers
def _html_to_text(fragment: str | None) -> str:
    if not fragment:
        return ""
    text = BeautifulSoup(fragment, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _next_data(page_html: str) -> dict | None:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page_html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1)).get("props", {}).get("pageProps")
    except json.JSONDecodeError:
        return None


def _visible_text(page_html: str) -> str:
    soup = BeautifulSoup(page_html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))


def fetch(url: str) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
    resp.raise_for_status()
    return resp.text


# --------------------------------------------------------------------------- extractors
def extract_scheme(page_props: dict) -> tuple[dict, list[dict]]:
    d = page_props.get("mfServerSideData") or {}
    rs = (d.get("return_stats") or [{}])[0] or {}
    managers = [
        m.get("person_name") for m in (d.get("fund_manager_details") or []) if m.get("person_name")
    ]
    lock = d.get("lock_in") or {}
    facts = {
        "scheme_name": d.get("scheme_name"),
        "fund_name": d.get("fund_name"),
        "fund_house": d.get("fund_house"),
        "category": d.get("category"),
        "sub_category": d.get("sub_category"),
        "plan_type": d.get("plan_type"),
        "option": d.get("scheme_type"),
        "expense_ratio": d.get("expense_ratio"),
        "exit_load": d.get("exit_load"),
        "min_sip_investment": d.get("min_sip_investment"),
        "min_lumpsum_investment": d.get("min_investment_amount"),
        "min_additional_investment": d.get("mini_additional_investment"),
        "sip_allowed": d.get("sip_allowed"),
        "lock_in_years": lock.get("years") if lock else None,
        "lock_in_months": lock.get("months") if lock else None,
        "lock_in_days": lock.get("days") if lock else None,
        "riskometer": rs.get("risk") or d.get("nfo_risk"),  # label shown on page, e.g. "Very High"
        "benchmark": d.get("benchmark_name") or d.get("benchmark"),
        "fund_managers": managers or ([d["fund_manager"]] if d.get("fund_manager") else []),
        "aum_cr": d.get("aum"),
        "nav": d.get("nav"),
        "nav_date": d.get("nav_date"),
        "top_holdings": [
            {"company": h.get("company_name"), "sector": h.get("sector_name"),
             "weight_pct": h.get("corpus_per")}
            for h in sorted(d.get("holdings") or [], key=lambda x: -(x.get("corpus_per") or 0))[:10]
            if h.get("company_name")
        ],
        "holdings_date": ((d.get("holdings") or [{}])[0].get("portfolio_date") or "")[:10] or None,
        "tax_note": (d.get("category_info") or {}).get("tax_impact"),
        "launch_date": d.get("launch_date"),
        "stamp_duty": d.get("stamp_duty"),
        "registrar": (d.get("rta_details") or {}).get("rta_name") or d.get("registrar_agent"),
        "objective": _html_to_text(d.get("description")),
        "isin": d.get("isin"),
    }
    return facts, []


def extract_amc(page_props: dict) -> tuple[dict, list[dict]]:
    blocks = page_props.get("amcMainPageData") or []
    facts: dict = {}
    sections: list[dict] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        ki = block.get("key_information")
        if isinstance(ki, dict):
            keep = [
                "fund_house", "amc_incorporation_date", "sponsor_name", "trustee_organisation",
                "name_of_trustee", "md", "ceo", "cio", "compliance_officer",
                "investor_service_officer", "total_aum",
            ]
            facts.update({k: ki.get(k) for k in keep if ki.get(k)})
        for item in block.get("contentList") or []:
            text = _html_to_text(item.get("content"))
            if text:
                sections.append({"heading": item.get("title") or "", "text": text})
    return facts, sections


# --------------------------------------------------------------------------- main
def load_page(page: dict, fetched_at: str) -> dict:
    raw_html = fetch(page["url"])
    props = _next_data(raw_html)
    facts: dict = {}
    sections: list[dict] = []
    if props:
        if page["page_type"] == "scheme":
            facts, sections = extract_scheme(props)
        else:
            facts, sections = extract_amc(props)
    if not facts and not sections:  # fallback: visible text
        sections = [{"heading": page["title"], "text": _visible_text(raw_html)}]

    return {
        "doc_id": page["doc_id"],
        "page_type": page["page_type"],
        "title": page["title"],
        "url": page["url"],
        "fetched_at": fetched_at,
        "facts": facts,
        "sections": sections,
    }


def run() -> list[dict]:
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).date().isoformat()
    docs = []
    for page in config.SOURCE_PAGES:
        doc = load_page(page, fetched_at)
        out = config.RAW_DIR / f"{doc['doc_id']}.json"
        out.write_text(json.dumps(doc, indent=2, ensure_ascii=False))
        print(f"[Phase 1] loaded {page['doc_id']:<10} facts={len(doc['facts']):>2} "
              f"sections={len(doc['sections'])}  <- {page['url']}")
        docs.append(doc)
    return docs


def read_raw() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(config.RAW_DIR.glob("*.json"))]


if __name__ == "__main__":
    run()
