"""Phase 5 — Retrieval.

Two evidence sources, merged and ranked:
1. the fact table (exact scheme + fact-type match from the loading stage), and
2. vector search over the Chroma collection (top-k, filtered to the scheme when known).

Ranking = cosine similarity + small bonuses for matching fact type, scheme and source tier.
When sources disagree, the higher tier wins (T1 HDFC docs > T2 AMFI/SEBI > T3 Groww),
then the newer as-of date.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from . import config
from .embed import get_collection, get_embedder
from .router import Route


@dataclass
class Evidence:
    text: str
    url: str
    title: str
    tier: str
    as_of_date: str
    scheme: str
    fact_type: str | None
    score: float
    kind: str           # "fact" | "chunk"
    chunk_id: str = ""


@lru_cache(maxsize=1)
def _facts() -> list[dict]:
    return json.loads(config.FACTS_PATH.read_text(encoding="utf-8"))


def _tier_rank(tier: str) -> int:
    return {"T1": 0, "T2": 1, "T3": 2}.get(tier, 3)


def fact_lookup(scheme: str, fact_type: str) -> list[dict]:
    """All matching facts, best first (tier, then newest as-of date)."""
    rows = [f for f in _facts() if f["scheme"] == scheme and f["fact_type"] == fact_type]
    return sorted(rows, key=lambda f: (_tier_rank(f["tier"]), -int(f["as_of_date"].replace("-", ""))))


def best_fact(scheme: str, fact_type: str) -> dict | None:
    rows = fact_lookup(scheme, fact_type)
    return rows[0] if rows else None


def vector_search(question: str, r: Route, k: int = config.TOP_K) -> list[Evidence]:
    col = get_collection()
    qvec = get_embedder().encode([question])[0].tolist()
    where = None
    if len(r.schemes) == 1:
        where = {"scheme": {"$in": [r.schemes[0], "all"]}}
    res = col.query(query_embeddings=[qvec], n_results=min(k * 3, col.count()), where=where)
    out = []
    for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        sim = 1.0 - float(dist)
        bonus = config.TIER_BONUS.get(meta["tier"], 0.0)
        ft = meta.get("fact_type") or None
        if r.fact_type and (ft == r.fact_type or (ft == "key_facts" and r.fact_type in
                                                  {"riskometer", "min_sip", "expense_ratio", "lock_in", "benchmark"})):
            bonus += config.BONUS_FACT_TYPE
        if r.schemes and meta["scheme"] in r.schemes:
            bonus += config.BONUS_SCHEME
        out.append(Evidence(doc, meta["url"], meta["title"], meta["tier"], meta["as_of_date"], meta["scheme"],
                            ft, round(sim + bonus, 4), "chunk", cid))
    out.sort(key=lambda e: (-e.score, _tier_rank(e.tier)))
    return out[:k]


def retrieve(question: str, r: Route) -> list[Evidence]:
    """Return ranked evidence. The first item is the one the answer will cite."""
    evidence: list[Evidence] = []
    if r.fact_type and len(r.schemes) == 1:
        f = best_fact(r.schemes[0], r.fact_type)
        if f:
            evidence.append(Evidence(f"{config.SCHEMES[f['scheme']]} — {f['fact_type'].replace('_', ' ')}: {f['value']}",
                                     f["url"], f["title"], f["tier"], f["as_of_date"], f["scheme"], f["fact_type"],
                                     1.0 + config.TIER_BONUS.get(f["tier"], 0), "fact"))
    chunks = vector_search(question, r)
    # put a chunk from the cited fact's own source right after it, so the LLM sees the full wording
    if evidence:
        same = [c for c in chunks if c.url == evidence[0].url]
        rest = [c for c in chunks if c.url != evidence[0].url]
        chunks = same + rest
    evidence.extend(chunks)
    return evidence


def is_confident(evidence: list[Evidence]) -> bool:
    return bool(evidence) and evidence[0].score >= config.MIN_SCORE
