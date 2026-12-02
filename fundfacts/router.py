"""Phase 4 — Routing. Runs before any retrieval or LLM call.

Order matters: PII first (so personal data is never logged or sent anywhere),
then intent (so advice / performance questions never reach the LLM),
then scheme + fact detection.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import config
from .chunk import mentions

# ------------------------------------------------------------------ PII
_PII_PATTERNS = {
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I),
    "Aadhaar": re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"),
    "OTP": re.compile(r"\b(?:otp|one[\s-]?time[\s-]?password|pin)\b\D{0,15}\d{4,8}\b", re.I),
    "account/folio number": re.compile(r"\b(?:a/?c|acct|account|folio|ifsc)\b(?:\s*(?:no\.?|number|is|:|#))*\s*(?=[A-Z]*\d)[\dA-Z]{6,18}\b", re.I),
    "long number": re.compile(r"(?<![\d.,₹])\d{9,18}(?![\d.,%])"),
}


def find_pii(text: str) -> list[str]:
    return [name for name, pat in _PII_PATTERNS.items() if pat.search(text)]


def redact(text: str) -> str:
    for name, pat in _PII_PATTERNS.items():
        text = pat.sub(f"[{name} removed]", text)
    return text


# ------------------------------------------------------------------ intent
_ADVICE = [
    r"\bshould i\b", r"\bshall i\b", r"\bis it (a )?good\b", r"\bgood (fund|time|investment|choice|option)\b",
    r"\bworth (it|investing|buying)\b", r"\bwhich (is|one is|fund is) (better|best)\b", r"\bbetter than\b",
    r"\bbest (fund|scheme|option|mutual fund)\b", r"\brecommend", r"\bsuggest\b", r"\badvi[cs]e\b",
    r"\b(buy|sell|hold|switch|exit|stop|redeem) (it|this|now|my|the)\b", r"\bfor me\b", r"\bmy portfolio\b",
    r"\bsafe to invest\b", r"\bsuitable for me\b", r"\bwhere (should|can) i invest\b", r"\bvs\.?\b|\bversus\b",
    r"\bcompare\b", r"\binvest (now|today|more)\b", r"\bgood for (long|short)\b",
]
_PERFORMANCE = [
    r"\breturns?\b", r"\bcagr\b", r"\bperform", r"\bhow much (will|would|can) i (get|earn|make)\b",
    r"\bprofit\b", r"\bgrowth rate\b", r"\byield\b", r"\b\d+\s?%\s?(return|p\.?a)", r"\bxirr\b",
    r"\boutperform", r"\bbeat (the )?(market|index|benchmark)\b", r"\bnav (history|trend|chart)\b",
    r"\brank(ing)?\b", r"\bstar rating\b", r"\bwill it (go up|grow|rise|fall)\b",
]
_HOW_TO = [r"\bhow (do|can|to)\b", r"\bwhere (do|can) i (get|download|find)\b", r"\bsteps?\b", r"\bprocess\b",
           r"\bdownload\b"]
_GREETING = re.compile(r"^\s*(hi|hello|hey|namaste|good (morning|evening|afternoon)|thanks|thank you)\b[\s!.]*$", re.I)
_DOMAIN = ["fund", "scheme", "sip", "nav", "elss", "hdfc", "expense", "exit", "load", "lock", "risk", "benchmark",
           "manager", "statement", "capital gain", "mutual", "ter", "kim", "sid", "lump", "invest", "cap", "amc",
           "redeem", "redemption", "amfi", "sebi", "riskometer", "cas"]
_OTHER_AMCS = ["sbi", "icici", "axis", "nippon", "kotak", "mirae", "parag parikh", "ppfas", "quant", "tata",
               "uti", "dsp", "aditya birla", "motilal", "franklin", "canara", "edelweiss", "bandhan", "hsbc",
               "invesco", "groww mutual", "groww amc", "navi", "zerodha"]
_OTHER_HDFC = ["small cap", "smallcap", "balanced advantage", "hybrid", "liquid", "debt", "gold", "index fund",
               "nifty 50 index", "focused", "multi cap", "multicap", "value fund", "dividend yield", "infrastructure",
               "banking", "children", "retirement", "large and mid", "large & mid", "arbitrage", "overnight"]


@dataclass
class Route:
    intent: str                     # fact | how_to | definition | advice | performance | out_of_scope | pii | greeting
    schemes: list[str] = field(default_factory=list)
    fact_type: str | None = None
    pii: list[str] = field(default_factory=list)
    reason: str = ""


def detect_schemes(q: str) -> list[str]:
    low = q.lower()
    squashed = re.sub(r"[\s\-_]+", "", low)
    found = []
    for key, aliases in config.SCHEME_ALIASES.items():
        for a in aliases:
            if (" " in a and a in low) or re.sub(r"[\s\-_]+", "", a) in squashed:
                found.append(key)
                break
    # "flexi" also appears inside nothing else; "equity fund" only counts if no other scheme matched
    if "flexi_cap" in found and len(found) > 1 and not re.search(r"flexi", low):
        found.remove("flexi_cap")
    return found


def detect_fact(q: str) -> str | None:
    best, best_len = None, 0
    for fact, words in config.FACT_KEYWORDS.items():
        for w in words:
            if mentions(q, [w]) and len(w) > best_len:
                best, best_len = fact, len(w)
    return best


def route(question: str) -> Route:
    q = question.strip()
    pii = find_pii(q)
    if pii:
        return Route("pii", pii=pii, reason="personal data detected")
    low = q.lower()
    if not q or _GREETING.match(q):
        return Route("greeting")

    schemes, fact = detect_schemes(q), detect_fact(q)

    if any(re.search(p, low) for p in _ADVICE):
        return Route("advice", schemes, fact, reason="opinion / recommendation requested")
    # "exit load" mentions "load", not returns; only flag performance if no plain fact was asked
    if any(re.search(p, low) for p in _PERFORMANCE) and fact not in {"statement", "exit_load", "expense_ratio"}:
        return Route("performance", schemes, fact, reason="returns / performance requested")
    if any(a in low for a in _OTHER_AMCS) and "hdfc" not in low:
        return Route("out_of_scope", schemes, fact, reason="other fund house")
    if any(o in low for o in _OTHER_HDFC) and not schemes:
        return Route("out_of_scope", schemes, fact, reason="HDFC scheme not covered")
    if not schemes and not fact and not any(d in low for d in _DOMAIN):
        return Route("out_of_scope", reason="not about mutual funds")
    if fact == "statement" or (not schemes and any(re.search(p, low) for p in _HOW_TO)):
        return Route("how_to", schemes, fact or "statement")
    if re.search(r"\bwhat (is|are|does) (a |an |the )?(riskometer|risk-o-meter|elss|sip|expense ratio|ter|exit load|lock-?in|benchmark|kim|sid|cas)\b", low) and not schemes:
        return Route("definition", schemes, fact)
    return Route("fact", schemes, fact)
