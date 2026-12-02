"""Phase 2 — Chunking.

Strategy: structure first, size second.
1. Cut each document at its own section headings (e.g. "Exit Load", "Fund Managers").
2. Pack the lines of a section into chunks of at most CHUNK_MAX_TOKENS,
   carrying CHUNK_OVERLAP_TOKENS of overlap when a section is long.
3. Never mix two sources or two sections in one chunk.
Short sections are kept (a one-line "Exit load: Nil" is exactly what users ask for).
"""
from __future__ import annotations

import json
import re

from . import config

# headings seen in the corpus -> the fact type they hold (None = general text)
SECTION_HEADINGS: dict[str, str | None] = {
    # HDFC scheme pages
    "About": None, "Riskometer": "riskometer", "Min SIP": "min_sip", "TER": "expense_ratio",
    "Lock in": "lock_in", "Benchmark": "benchmark", "Fund Managers": "fund_manager",
    "Downloads": None, "Exit Load": "exit_load", "Product Labelling": "riskometer",
    "Product Suitability": None, "FAQs": None,
    # KIM extracts
    "Scheme type": None, "Investment objective": None, "Fund managers (tenure as on September 30, 2026)": "fund_manager",
    "Plans and options": None, "Minimum application amount": "min_lumpsum", "Load structure": "exit_load",
    "Lock-in": "lock_in", "Total Expense Ratio (actual, audited, financial year ended March 31, 2026)": "expense_ratio",
    "Account statements": "statement",
    # Groww pages
    "Minimum investments": "min_sip", "Exit load, stamp duty and tax": "exit_load", "Fund management": "fund_manager",
    "Investment Objective": None, "Fund benchmark": "benchmark", "Expense ratio": "expense_ratio",
    # guides / regulator pages
    "What is a Capital Gain Statement?": "statement", "How to Get Capital Gain Statement for Mutual Fund schemes": "statement",
    "Points to Remember": "statement", "Monthly evaluation and disclosure": "riskometer", "Risk levels": "riskometer",
    "Where the label must appear": "riskometer", "When the level changes": "riskometer",
}

# a page's key-value tiles ("Riskometer / Very High / Min SIP / ₹ 100 ...") form one "Key facts" section
_TILE_LABELS = {"Riskometer", "Min SIP", "TER", "Lock in", "Benchmark", "Inception Date", "Entry Load", "Ideal for",
                "AUM", "Expense ratio", "Min. for SIP", "Fund size (AUM)", "Rating"}


def n_tokens(text: str) -> int:
    """Rough word-piece count; close enough to MiniLM's tokenizer for sizing."""
    return len(re.findall(r"\w+|[^\w\s]", text))


def _sections(text: str) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    current, buf = "Overview", []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        if line in _TILE_LABELS and i + 1 < len(lines):
            # a run of "Label / value (1-2 lines)" tiles becomes one "Key facts" section
            pairs: list[str] = []
            while i < len(lines) and lines[i] in _TILE_LABELS:
                label, vals = lines[i], []
                i += 1
                while i < len(lines) and lines[i] not in _TILE_LABELS and len(vals) < 2:
                    if vals and (lines[i] in SECTION_HEADINGS or n_tokens(lines[i]) > 12):
                        break
                    vals.append(lines[i])
                    i += 1
                pairs.append(f"{label}: {' '.join(vals)}")
            if buf:
                sections.append((current, buf))
            sections.append(("Key facts", pairs))
            current, buf = "Overview (cont.)", []
            continue
        heading = next((h for h in SECTION_HEADINGS if line == h or line.startswith(h + " ") and len(line) < len(h) + 25
                        and h in {"About"}), None)
        if heading or line in SECTION_HEADINGS:
            if buf:
                sections.append((current, buf))
            current, buf = line, []
        else:
            buf.append(line)
        i += 1
    if buf:
        sections.append((current, buf))
    return sections


def _pack(lines: list[str]) -> list[str]:
    chunks, cur, cur_tok = [], [], 0
    for line in lines:
        t = n_tokens(line)
        if cur and cur_tok + t > config.CHUNK_MAX_TOKENS:
            chunks.append("\n".join(cur))
            # overlap: keep trailing lines worth ~CHUNK_OVERLAP_TOKENS
            keep, kt = [], 0
            for prev in reversed(cur):
                kt += n_tokens(prev)
                if kt > config.CHUNK_OVERLAP_TOKENS:
                    break
                keep.insert(0, prev)
            cur, cur_tok = keep, sum(n_tokens(x) for x in keep)
        if t > config.CHUNK_MAX_TOKENS:  # a single very long line: split by sentences
            for sent in re.split(r"(?<=[.!?])\s+", line):
                chunks.extend(_pack([sent]) if n_tokens(sent) <= config.CHUNK_MAX_TOKENS else [sent])
            continue
        cur.append(line)
        cur_tok += t
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def mentions(text: str, words: list[str]) -> bool:
    low = f" {text.lower()} "
    return any(re.search(rf"(?<![a-z]){re.escape(w.strip())}(?:s|es|ed|ing)?(?![a-z])", low) for w in words)


def _fact_type_for(section: str, text: str) -> str | None:
    if section == "Key facts":
        return "key_facts"
    ft = SECTION_HEADINGS.get(section)
    if ft:
        return ft
    for fact, words in config.FACT_KEYWORDS.items():
        if mentions(text, words[:2]):
            return fact
    return None


def chunk_doc(doc: dict) -> list[dict]:
    out = []
    for s_idx, (section, lines) in enumerate(_sections(doc["text"])):
        for c_idx, body in enumerate(_pack(lines)):
            if n_tokens(body) < 3:
                continue
            out.append({
                "chunk_id": f"{doc['id']}#{s_idx:02d}-{c_idx}",
                "source_id": doc["id"], "tier": doc["tier"], "scheme": doc["scheme"],
                "section": section, "fact_type": _fact_type_for(section, body),
                "text": body, "url": doc["url"], "title": doc["title"], "as_of_date": doc["as_of_date"],
                "n_tokens": n_tokens(body),
            })
    return out


def run() -> dict:
    docs = [json.loads(l) for l in config.DOCS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    chunks = [c for d in docs for c in chunk_doc(d)]
    config.CHUNKS_PATH.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n",
                                  encoding="utf-8")
    toks = [c["n_tokens"] for c in chunks]
    return {"chunks": len(chunks), "max_tokens": max(toks), "mean_tokens": round(sum(toks) / len(toks), 1)}


def embed_text(chunk: dict) -> str:
    """What actually gets embedded: a context prefix + the chunk text."""
    scheme = config.SCHEMES.get(chunk["scheme"], "HDFC Mutual Fund (all schemes)")
    return f"{scheme} | {chunk['section']}\n{chunk['text']}"
