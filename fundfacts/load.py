"""Phase 1 — Loading.

Reads every allow-listed source, removes content the assistant must never quote
(returns, NAV history, rankings), and pulls labelled facts into a small table.

Default mode reads the snapshots in data/raw/ (captured 2 Dec 2026), so the
index is reproducible. `--live` re-fetches the same allow-listed URLs.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from . import config
from .sources import Source, assert_allowed, load_sources

# ---------------------------------------------------------------- reading


def read_snapshot(src: Source) -> str:
    raw = (config.RAW_DIR / src.snapshot).read_text(encoding="utf-8")
    header, _, body = raw.partition("\n---\n")
    url_line = next((l for l in header.splitlines() if l.startswith("URL:")), "")
    if url_line.removeprefix("URL:").strip() != src.url:
        raise ValueError(f"snapshot {src.snapshot} does not match the allow-listed URL")
    return body.strip()


def fetch_live(src: Source) -> str:  # pragma: no cover - needs internet
    """Re-fetch an allow-listed page. PDFs are read with pypdf."""
    import io

    import requests
    from bs4 import BeautifulSoup

    assert_allowed(src.url)
    resp = requests.get(src.url, timeout=30, headers={"User-Agent": "Mozilla/5.0 FundFacts/1.0"},
                        allow_redirects=True)
    resp.raise_for_status()
    if src.url.lower().split("?")[0].endswith(".pdf"):
        from pypdf import PdfReader

        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(resp.content)).pages)
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body
    return main.get_text("\n", strip=True)


# ---------------------------------------------------------------- cleaning

# blocks that hold performance data: (start marker, end marker) — end line is kept
_DROP_BLOCKS = [
    ("NAV and Historical Performance", "Fund Managers"),
    ("Return calculator", "Holdings"),
    ("Over the past Total investment", "Holdings"),
    ("Returns and rankings", "Exit load, stamp duty"),
    ("Click here to view performance", "Fund Managers"),
]
_NAV_SENTENCE = re.compile(r"\s*and the Latest NAV as of [^.]*?is ₹[\d,]+\.\d+\.?", re.I)


def clean_text(text: str) -> str:
    lines = [l.rstrip() for l in text.splitlines()]
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # performance blocks
        block = next((b for b in _DROP_BLOCKS if line.startswith(b[0])), None)
        if block:
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith(block[1]):
                j += 1
            i = j
            continue
        # "Returns / since inception / 15.53%" tile
        if line == "Returns" and _next_nonblank(lines, i) == "since inception":
            i = _skip_until(lines, i, lambda s: s.endswith("%")) + 1
            continue
        # NAV tiles: "NAV (01/12/2026)" / "NAV: 01 Dec '26" followed by a value line
        if re.match(r"^NAV\s*(\(|:)", line):
            i = _skip_until(lines, i + 1, lambda s: s.startswith("₹")) + 1
            continue
        if line in {"Growth Option", "INVEST NOW", "Graph", "Table"}:
            i += 1
            continue
        out.append(_NAV_SENTENCE.sub(".", lines[i]))
        i += 1
    cleaned = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _next_nonblank(lines: list[str], i: int) -> str:
    for l in lines[i + 1:]:
        if l.strip():
            return l.strip()
    return ""


def _skip_until(lines: list[str], i: int, pred) -> int:
    j = i
    while j < len(lines) and not pred(lines[j].strip()):
        j += 1
    return min(j, len(lines) - 1)


# ---------------------------------------------------------------- facts


@dataclass
class Fact:
    scheme: str
    fact_type: str
    value: str
    source_id: str
    url: str
    title: str
    tier: str
    as_of_date: str


def _value_after(lines: list[str], label: str) -> str | None:
    for i, l in enumerate(lines):
        if l.strip().lower() == label.lower():
            v = _next_nonblank(lines, i)
            return v or None
    return None


def _block_after(lines: list[str], start: str, stop: str) -> list[str]:
    try:
        i = next(k for k, l in enumerate(lines) if l.strip().lower() == start.lower())
    except StopIteration:
        return []
    block = []
    for l in lines[i + 1:]:
        if l.strip().startswith(stop):
            break
        if l.strip():
            block.append(l.strip().lstrip("●•").strip())
    return block


_ROLE_WORDS = ("manager", "manger", "equit", "analyst", "senior", "member", "head", "overseas", "investments")


def _people(block: list[str]) -> list[str]:
    """Names from a 'Fund Managers' block; anyone listed after 'OVERSEAS' is tagged."""
    names, overseas = [], False
    for l in block:
        if l.strip().upper() == "OVERSEAS":
            overseas = True
            continue
        if any(w in l.lower() for w in _ROLE_WORDS) or len(l.split()) > 5 or re.search(r"\d", l):
            continue
        name = re.sub(r"^(Mr\.|Ms\.|Mrs\.)\s*", "", l)
        names.append(f"{name} (overseas investments)" if overseas else name)
    return names


def extract_facts(src: Source, text: str) -> list[Fact]:
    lines = text.splitlines()
    facts: dict[str, str] = {}

    if src.doc_type == "scheme_page":
        risk = _value_after(lines, "Riskometer")
        if risk:
            facts["riskometer"] = risk
        sip = _value_after(lines, "Min SIP")
        if sip:
            facts["min_sip"] = sip.replace("₹ ", "₹")
        ter = _value_after(lines, "TER")
        if ter and re.match(r"^\d+(\.\d+)?$", ter):
            facts["expense_ratio"] = f"{ter}%"
        lock = _value_after(lines, "Lock in")
        if lock:
            facts["lock_in"] = "No lock-in period" if lock.upper() == "NA" else lock
        bench = _value_after(lines, "Benchmark")
        if bench:
            facts["benchmark"] = bench
        exit_block = _block_after(lines, "Exit Load", "Product Labelling")
        if exit_block:
            facts["exit_load"] = " ".join(exit_block)
        managers = _people(_block_after(lines, "Fund Managers", "Portfolio Allocation"))
        if managers:
            facts["fund_manager"] = ", ".join(managers)
        m = re.search(r"minimum application amount being ₹\s?([\d,]+)", text)
        if m:
            facts["min_lumpsum"] = f"₹{m.group(1)}"

    elif src.doc_type == "kim":
        m = re.search(r"Purchase \(including switch-in\): (Rs\. ?[\d,]+.*?)\.\s+Additional", text)
        if m:
            facts["min_lumpsum"] = m.group(1)
        lock_block = _block_after(lines, "Lock-in", "Total Expense Ratio")
        if lock_block:
            facts["lock_in"] = lock_block[0]
        m = re.search(r"Exit load: ([^\n]+)", text)
        if m:
            facts["exit_load"] = m.group(1).strip()
        m = re.search(r"Direct Plan: ([\d.]+% p\.a\.)", text)
        if m:
            facts["expense_ratio_audited_fy26"] = f"{m.group(1)} (Direct Plan, audited, year ended 31 March 2026)"

    elif src.doc_type == "platform_page":
        m = re.search(r"^(Low|Low to Moderate|Moderate|Moderately High|High|Very High) Risk$", text, re.M)
        if m:
            facts["riskometer"] = m.group(1)
        er = _value_after(lines, "Expense ratio")
        if er:
            facts["expense_ratio"] = er
        sip = _value_after(lines, "Min. for SIP")
        if sip:
            facts["min_sip"] = sip
        first = _value_after(lines, "Min. for 1st investment")
        if first:
            facts["min_lumpsum"] = first
        el = _value_after(lines, "Exit load")
        if el:
            facts["exit_load"] = el
        bench = _value_after(lines, "Fund benchmark")
        if bench:
            facts["benchmark"] = bench
        if re.search(r"3Y Lock-in", text):
            facts["lock_in"] = "3 years"

    return [
        Fact(src.scheme, k, v, src.id, src.url, src.title, src.tier, src.as_of_date)
        for k, v in facts.items()
    ]


# ---------------------------------------------------------------- run

EXPECTED_FACTS = ["expense_ratio", "exit_load", "min_sip", "min_lumpsum", "lock_in", "riskometer", "benchmark",
                  "fund_manager"]


def run(live: bool = False) -> dict:
    docs, facts = [], []
    for src in load_sources():
        text = fetch_live(src) if live else read_snapshot(src)
        text = clean_text(text)
        docs.append({**asdict_source(src), "text": text})
        facts.extend(extract_facts(src, text))

    config.DOCS_PATH.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs) + "\n", encoding="utf-8")
    config.FACTS_PATH.write_text(json.dumps([asdict(f) for f in facts], ensure_ascii=False, indent=1), encoding="utf-8")

    gaps = []
    for scheme in config.SCHEMES:
        have = {f.fact_type for f in facts if f.scheme == scheme}
        gaps += [{"scheme": scheme, "fact_type": t} for t in EXPECTED_FACTS if t not in have]
    config.FACT_GAPS_PATH.write_text(json.dumps(gaps, indent=1), encoding="utf-8")
    return {"docs": len(docs), "facts": len(facts), "gaps": len(gaps)}


def asdict_source(src: Source) -> dict:
    return {k: getattr(src, k) for k in ("id", "tier", "scheme", "doc_type", "title", "url", "as_of_date")}
