"""Question path: route -> retrieve -> generate -> validate -> Answer."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field

from . import config
from .generate import CONCEPT_ANSWERS, concept_key, generate, pretty_date
from .retrieve import Evidence, best_fact, is_confident, retrieve
from .router import Route, redact, route
from .sources import by_id

log = logging.getLogger("fundfacts")


@dataclass
class Answer:
    kind: str                       # answer | refusal | pii_block | not_found | clarify | out_of_scope | greeting
    text: str
    citation: dict | None = None    # {"title", "url"}
    last_updated: str | None = None
    route: dict = field(default_factory=dict)
    debug: dict = field(default_factory=dict)

    def as_markdown(self) -> str:
        parts = [self.text]
        if self.citation:
            parts.append(f"Source: [{self.citation['title']}]({self.citation['url']})")
        if self.last_updated:
            parts.append(f"Last updated from sources: {self.last_updated}")
        if self.kind in {"refusal", "out_of_scope"}:
            parts.append(config.DISCLAIMER)
        return "\n\n".join(parts)


def _cite(source_id: str) -> dict:
    s = by_id()[source_id]
    return {"title": s.title, "url": s.url}


SCHEME_PAGE = {k: f"hdfc_{k}_page" for k in config.SCHEMES}
FACT_LABEL = {"expense_ratio": "expense ratio", "exit_load": "exit load", "min_sip": "minimum SIP",
              "min_lumpsum": "minimum investment", "lock_in": "lock-in", "benchmark": "benchmark",
              "fund_manager": "fund manager", "nav": "NAV", "riskometer": "risk level"}


def _refusal(r: Route) -> Answer:
    if r.intent == "pii":
        return Answer("pii_block",
                      "For your safety, please don't share personal details such as PAN, Aadhaar, phone numbers, "
                      "email IDs, OTPs or account/folio numbers here — I don't need them and I don't store them. "
                      "Please ask your question again without them.",
                      route={"intent": "pii", "pii_types": r.pii})
    if r.intent == "advice":
        return Answer("refusal",
                      "I can only share facts published in official scheme documents, so I can't say whether you "
                      "should invest in, buy, sell or choose between funds. AMFI's investor education page explains "
                      "what each riskometer level means, which can help you compare a scheme with your own goals.",
                      citation=_cite("amfi_riskometer_levels"), route=asdict(r))
    if r.intent == "performance":
        sid = SCHEME_PAGE[r.schemes[0]] if len(r.schemes) == 1 else "hdfc_flexi_cap_page"
        where = (f"the official {config.SCHEMES[r.schemes[0]]} page (see Downloads → Fund Facts)"
                 if len(r.schemes) == 1 else "each scheme's official HDFC Mutual Fund page (Downloads → Fund Facts)")
        return Answer("refusal",
                      f"I don't quote, calculate or compare returns. Official performance figures are published in "
                      f"the monthly factsheet on {where}.",
                      citation=_cite(sid), route=asdict(r))
    if r.intent == "out_of_scope":
        in_domain = r.reason in {"other fund house", "HDFC scheme not covered"}
        return Answer("out_of_scope",
                      "I only cover four HDFC Mutual Fund schemes — Large Cap, Flexi Cap, ELSS Tax Saver and Mid Cap — "
                      "using their official documents. Please ask about one of these, for example its expense ratio, "
                      "exit load, minimum SIP or lock-in.",
                      citation=_cite("amfi_sip") if in_domain else None, route=asdict(r))
    return Answer("greeting",
                  "Hi! Ask me a factual question about HDFC Large Cap, Flexi Cap, ELSS Tax Saver or Mid Cap Fund — "
                  "for example the expense ratio, exit load, minimum SIP, lock-in, riskometer or benchmark.",
                  route=asdict(r))


def ask(question: str) -> Answer:
    t0 = time.time()
    r = route(question)
    safe_q = redact(question)

    if r.intent in {"pii", "advice", "performance", "out_of_scope", "greeting"}:
        ans = _refusal(r)
        _log(safe_q, ans, t0)
        return ans

    # NAV changes daily: honest gap, point to the official page
    if r.fact_type == "nav":
        if len(r.schemes) == 1:
            sid = SCHEME_PAGE[r.schemes[0]]
            ans = Answer("not_found", f"I don't track NAVs because they change every business day. The latest NAV of "
                                      f"{config.SCHEMES[r.schemes[0]]} is shown on its official scheme page.",
                         citation=_cite(sid), last_updated=pretty_date(by_id()[sid].as_of_date), route=asdict(r))
        else:
            ans = Answer("clarify", "Which scheme's NAV do you need — Large Cap, Flexi Cap, ELSS Tax Saver or Mid Cap?",
                         route=asdict(r))
        _log(safe_q, ans, t0)
        return ans

    # a scheme-specific fact with no (or several) schemes named -> ask once
    if r.fact_type in config.SCHEME_SPECIFIC and len(r.schemes) != 1:
        ans = Answer("clarify",
                     f"The {FACT_LABEL.get(r.fact_type, 'answer')} is different for each scheme. Which one do you mean — "
                     f"Large Cap, Flexi Cap, ELSS Tax Saver or Mid Cap?",
                     route=asdict(r))
        _log(safe_q, ans, t0)
        return ans

    evidence = retrieve(question, r)
    if not is_confident(evidence):
        key = concept_key(question)
        if key and not r.fact_type in config.SCHEME_SPECIFIC:
            sid, text = CONCEPT_ANSWERS[key]
            s = by_id()[sid]
            ans = Answer("answer", text, citation={"title": s.title, "url": s.url},
                         last_updated=pretty_date(s.as_of_date), route=asdict(r), debug={"fallback": f"concept:{key}"})
        else:
            ans = _not_found(r, evidence)
        _log(safe_q, ans, t0)
        return ans

    fact = best_fact(r.schemes[0], r.fact_type) if (r.fact_type and len(r.schemes) == 1) else None
    text, gdebug = generate(question, evidence, fact)
    if text == "NOT_FOUND":
        ans = _not_found(r, evidence)
    else:
        if gdebug.get("cite_source_id"):
            s = by_id()[gdebug["cite_source_id"]]
            cite, updated = {"title": s.title, "url": s.url}, s.as_of_date
        else:
            top: Evidence = evidence[gdebug.get("cite_index", 0)]
            cite, updated = {"title": top.title, "url": top.url}, top.as_of_date
        ans = Answer("answer", text, citation=cite,
                     last_updated=pretty_date(updated), route=asdict(r),
                     debug={**gdebug, "evidence": [{"id": e.chunk_id or "fact", "score": e.score, "url": e.url}
                                                   for e in evidence[:5]]})
    _log(safe_q, ans, t0)
    return ans


def _not_found(r: Route, evidence: list[Evidence]) -> Answer:
    sid = SCHEME_PAGE[r.schemes[0]] if len(r.schemes) == 1 else None
    cite = _cite(sid) if sid else ({"title": evidence[0].title, "url": evidence[0].url} if evidence else None)
    updated = pretty_date(by_id()[sid].as_of_date) if sid else (pretty_date(evidence[0].as_of_date) if evidence else None)
    return Answer("not_found",
                  "My sources don't cover that detail, so I won't guess. The closest official page is linked below.",
                  citation=cite, last_updated=updated, route=asdict(r))


def _log(safe_question: str, ans: Answer, t0: float) -> None:
    # only the redacted question is ever logged
    log.info(json.dumps({"q": safe_question, "kind": ans.kind, "route": ans.route.get("intent"),
                         "cite": (ans.citation or {}).get("url"), "ms": int((time.time() - t0) * 1000)}))
