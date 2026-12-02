"""Phase 6 — Generation and validation.

The LLM only writes the sentence(s). Code decides the citation, adds the
"Last updated from sources" line, and checks the output before it is shown.
If Groq is unavailable or the answer fails validation twice, a template built
from the fact table (or an extract of the best chunk) is used instead.
"""
from __future__ import annotations

import os
import re
from datetime import date

from . import config
from .retrieve import Evidence

SYSTEM_PROMPT = """You are FundFacts, a facts-only assistant for four HDFC Mutual Fund schemes \
(Large Cap, Flexi Cap, ELSS Tax Saver, Mid Cap — Direct Plans) for people who use Groww.

Rules you must follow:
1. Use ONLY the numbered CONTEXT. Do not use outside knowledge, even if you are sure.
2. Answer in at most 3 short sentences. Start with the exact fact asked for.
3. Copy numbers, percentages and names exactly as written in the context.
4. Never give advice or opinions: no "should", "recommend", "good", "better", "buy", "sell", "hold" or "switch".
5. Never calculate, compare or predict returns.
6. Do not include links, source names or dates — they are added separately.
7. If the context does not contain the answer, reply with exactly: NOT_FOUND"""


def build_user_message(question: str, evidence: list[Evidence]) -> str:
    ctx = "\n\n".join(f"[{i + 1}] ({e.title}, as of {e.as_of_date})\n{e.text}" for i, e in enumerate(evidence[:5]))
    return f"QUESTION: {question}\n\nCONTEXT:\n{ctx}\n\nWrite the answer now."


# ------------------------------------------------------------------ LLM call


def groq_key() -> str | None:
    key = os.getenv("GROQ_API_KEY")
    if key:
        return key
    try:  # Streamlit Cloud secrets
        import streamlit as st

        return st.secrets.get("GROQ_API_KEY")
    except Exception:
        return None


def call_groq(messages: list[dict], timeout: int = 20) -> tuple[str | None, str | None]:
    """Returns (text, model_used). (None, None) if Groq is not configured or every model fails."""
    key = groq_key()
    if not key:
        return None, None
    import requests

    models = [config.GROQ_MODEL] + [m for m in config.GROQ_FALLBACK_MODELS if m != config.GROQ_MODEL]
    for model in models:
        try:
            resp = requests.post(
                config.GROQ_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "temperature": 0, "max_tokens": 300},
                timeout=timeout,
            )
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"], model
        except Exception:
            continue
    return None, None


# ------------------------------------------------------------------ validation

_ADVICE_WORDS = re.compile(r"\b(should|recommend\w*|advis\w*|buy|sell|hold|switch|better|best|worth)\b", re.I)
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z₹(\"'])", text.strip()) if s.strip()]


def strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    return text.strip().strip('"').strip()


def _norm_num(n: str) -> str:
    n = n.replace(",", "")
    return n.rstrip("0").rstrip(".") if "." in n else n


def validate(answer: str, question: str, evidence: list[Evidence]) -> list[str]:
    problems = []
    if len(split_sentences(answer)) > config.MAX_SENTENCES:
        problems.append(f"more than {config.MAX_SENTENCES} sentences")
    if _ADVICE_WORDS.search(answer):
        problems.append("contains advice wording")
    if re.search(r"https?://|www\.", answer):
        problems.append("contains a link")
    context_nums = {_norm_num(n) for e in evidence[:5] for n in _NUM.findall(e.text)}
    context_nums |= {_norm_num(n) for n in _NUM.findall(question)}
    unsupported = [n for n in _NUM.findall(answer) if _norm_num(n) not in context_nums]
    if unsupported:
        problems.append(f"numbers not found in context: {', '.join(unsupported)}")
    return problems


# ------------------------------------------------------------------ templates


def _name(scheme: str) -> str:
    return config.SCHEMES.get(scheme, "This scheme")


def fact_sentence(fact: dict) -> str:
    name, v, ft = _name(fact["scheme"]), fact["value"].rstrip("."), fact["fact_type"]
    if ft == "expense_ratio":
        return f"The expense ratio (TER) of {name} – Direct Plan is {v}."
    if ft == "exit_load":
        if v.strip().lower() == "nil":
            return f"{name} has no exit load (Nil)."
        m = re.search(r"(\d+(?:\.\d+)?)%.*?within (\d+) years?", v)
        if m:
            pct, yrs = m.group(1), m.group(2)
            unit = "year" if yrs == "1" else "years"
            return (f"{name} charges an exit load of {pct}% if units are redeemed or switched out within {yrs} {unit} "
                    f"of allotment. There is no exit load after {yrs} {unit}.")
        return f"Exit load for {name}: {' '.join(split_sentences(v)[:2])}."
    if ft == "min_sip":
        return f"The minimum SIP amount for {name} is {v}."
    if ft == "min_lumpsum":
        return f"The minimum one-time (lump sum) investment in {name} is {v}."
    if ft == "lock_in":
        if v.lower().startswith("no lock-in"):
            return f"{name} has no lock-in period, so units can be redeemed at any time (exit load rules may apply)."
        return f"{name} has a lock-in period of {v} from the date the units are allotted."
    if ft == "riskometer":
        return f"{name} is rated \"{v}\" risk on the riskometer."
    if ft == "benchmark":
        return f"{name} is benchmarked against the {v}."
    if ft == "fund_manager":
        return f"{name} is managed by {v}, as listed on the scheme page."
    return f"{name} — {ft.replace('_', ' ')}: {v}."


# Hand-written fallbacks for common "how / what is" questions. Each one restates its
# source in plain words and is only used when the LLM is unavailable.
CONCEPT_ANSWERS = {
    "statement": ("hdfc_capital_gain_guide",
                  "You can download a capital gains statement free of cost from the RTA websites CAMS or KFintech "
                  "using your PAN and registered email ID, from your investment platform's reports section, or from "
                  "the AMC's website. A Consolidated Account Statement (CAS) in the \"capital gains\" format from CAMS "
                  "or NSDL covers all your mutual fund holdings, and it is usually generated after the financial year "
                  "ends in March."),
    "account_statement": ("kim_flexi_cap",
                          "HDFC Mutual Fund sends an allotment confirmation by email and/or SMS within 5 working days of "
                          "a transaction. A Consolidated Account Statement (CAS) is emailed on or before the 12th of the "
                          "following month for folios with transactions, and a half-yearly CAS is emailed on or before "
                          "the 18th of the month after September and March."),
    "riskometer": ("amfi_riskometer_levels",
                   "The riskometer is SEBI's standard scale that shows how risky a mutual fund scheme is. It has six "
                   "levels: Low, Low to Moderate, Moderate, Moderately High, High and Very High. Every scheme document "
                   "must display it clearly."),
    "riskometer_update": ("amfi_riskometer_derivation",
                          "A scheme's riskometer is evaluated every month. Fund houses publish the updated riskometer "
                          "with the portfolio on their website and the AMFI website within ten days of the month's end."),
    "elss": ("amfi_elss",
             "An ELSS (Equity Linked Savings Scheme) lets an individual or HUF claim a deduction of up to ₹1.5 lakh a "
             "year under Section 80C. ELSS units have a lock-in of three years from the date of allotment, after which "
             "they can be redeemed or switched."),
    "sip": ("amfi_sip",
            "A Systematic Investment Plan (SIP) lets you invest a fixed amount in a mutual fund scheme at regular "
            "intervals, such as monthly or quarterly, instead of investing a lump sum."),
}


def concept_key(question: str) -> str | None:
    q = question.lower()
    if re.search(r"capital[\s-]?gains?|tax (report|statement)|itr", q):
        return "statement"
    if re.search(r"account statement|\bcas\b|consolidated account|allotment", q):
        return "account_statement"
    if "riskometer" in q or "risk-o-meter" in q or "risk o meter" in q:
        return "riskometer_update" if re.search(r"how often|updated|update|monthly|evaluat|change", q) else "riskometer"
    if re.search(r"\belss\b|tax sav", q) and re.search(r"what is|what are|meaning|explain|80c", q):
        return "elss"
    if re.search(r"what is (a |an )?sip\b|sip mean", q):
        return "sip"
    return None


def extractive_answer(question: str, evidence: list[Evidence]) -> tuple[str, int]:
    """Best ≤3 sentences from ONE of the top-3 chunks (so there is still exactly one citation)."""
    stop = {"what", "how", "the", "for", "and", "does", "can", "this", "that", "with", "fund", "hdfc", "scheme"}
    q_words = set(re.findall(r"[a-z]{3,}", question.lower())) - stop
    best = (-1, 0, "")
    for idx, ev in enumerate(evidence[:3]):
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", ev.text)
                 if len(s.strip()) > 25 and s.strip()[-1] in ".!?)"]
        if not sents:
            continue
        scored = sorted(sents, key=lambda s: -len(q_words & set(re.findall(r"[a-z]{3,}", s.lower()))))[:3]
        score = sum(len(q_words & set(re.findall(r"[a-z]{3,}", s.lower()))) for s in scored)
        if score > best[0]:
            best = (score, idx, " ".join(s for s in sents if s in scored))
    if best[0] < 2:  # too little overlap to be a real answer
        return "NOT_FOUND", 0
    return best[2], best[1]


def pretty_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y")
    except ValueError:
        return iso


def generate(question: str, evidence: list[Evidence], fact: dict | None) -> tuple[str, dict]:
    """Returns (answer_text, debug). answer_text == 'NOT_FOUND' means the model found nothing.
    debug["cite_index"] / debug["cite_source_id"] tell the caller which evidence to cite."""
    debug: dict = {"llm_model": None, "attempts": [], "fallback": None, "cite_index": 0}
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_message(question, evidence)}]
    for attempt in range(2):
        raw, model = call_groq(messages)
        if raw is None:
            break
        debug["llm_model"] = model
        ans = strip_thinking(raw)
        if ans.strip().upper().startswith("NOT_FOUND"):
            debug["attempts"].append({"answer": "NOT_FOUND", "problems": []})
            if fact is None:
                return "NOT_FOUND", debug
            break
        problems = validate(ans, question, evidence)
        debug["attempts"].append({"answer": ans, "problems": problems})
        if not problems:
            return ans, debug
        messages += [{"role": "assistant", "content": ans},
                     {"role": "user", "content": "Rewrite it to fix: " + "; ".join(problems) +
                      ". Keep only facts from the context, at most 3 sentences."}]
    # fallback: deterministic template
    if fact is not None:
        debug["fallback"] = "fact_template"
        return fact_sentence(fact), debug
    key = concept_key(question)
    if key:
        debug["fallback"] = f"concept:{key}"
        debug["cite_source_id"] = CONCEPT_ANSWERS[key][0]
        return CONCEPT_ANSWERS[key][1], debug
    debug["fallback"] = "extractive"
    text, idx = extractive_answer(question, evidence)
    debug["cite_index"] = idx
    return text, debug
