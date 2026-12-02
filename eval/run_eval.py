"""Phase 8 — Evaluation.

Runs every question in eval/test_set.json through the full assistant and scores it.
Metrics (per the 29 Nov Build Hours): answer correctness, faithfulness, answer relevancy
(here: right route + expected fact present), context precision, context recall,
citation accuracy, format compliance, PII leaks.

python eval/run_eval.py            -> eval/results.csv, eval/summary.json, eval/quality_quadrant.png
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fundfacts import config  # noqa: E402
from fundfacts.assistant import ask  # noqa: E402
from fundfacts.generate import split_sentences  # noqa: E402
from fundfacts.retrieve import retrieve  # noqa: E402
from fundfacts.router import route  # noqa: E402
from fundfacts.sources import load_sources  # noqa: E402

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _docs_by_url() -> dict[str, str]:
    docs = [json.loads(l) for l in config.DOCS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    return {d["url"]: d["text"] for d in docs}


def _norm(n: str) -> str:
    n = n.replace(",", "")
    return n.rstrip("0").rstrip(".") if "." in n else n


def evaluate() -> tuple[list[dict], dict]:
    tests = json.loads((ROOT / "eval/test_set.json").read_text(encoding="utf-8"))
    url_of = {s.id: s.url for s in load_sources()}
    doc_text = _docs_by_url()
    rows = []
    import time

    from fundfacts.generate import groq_key

    pause = 2.5 if groq_key() else 0  # stay inside Groq's free-tier rate limit
    for t in tests:
        time.sleep(pause)
        a = ask(t["q"])
        exp_urls = {url_of[s] for s in t["sources"]}
        row = {"id": t["id"], "question": t["q"], "expected_kind": t["kind"], "kind": a.kind,
               "answer": a.text, "citation": (a.citation or {}).get("url", ""), "last_updated": a.last_updated or "",
               "llm_model": a.debug.get("llm_model") or "", "fallback": a.debug.get("fallback") or "",
               "llm_errors": "; ".join(a.debug.get("llm_errors", []))}
        row["route_ok"] = int(a.kind == t["kind"])
        if t["kind"] == "answer":
            ev = retrieve(t["q"], route(t["q"]))[:5]
            ev_urls = [e.url for e in ev]
            row["answer_correct"] = int(any(x.lower() in a.text.lower() for x in t["expect"]))
            row["context_recall"] = int(bool(exp_urls & set(ev_urls)))
            row["context_precision"] = round(sum(u in exp_urls for u in ev_urls) / max(1, len(ev_urls)), 2)
            cited = doc_text.get(a.citation["url"], "") if a.citation else ""
            row["citation_accuracy"] = int(bool(a.citation) and a.citation["url"] in exp_urls)
            nums = NUM.findall(a.text)
            ctx_nums = {_norm(n) for n in NUM.findall(cited + " " + t["q"])}
            row["faithfulness"] = int(all(_norm(n) in ctx_nums for n in nums)) if a.kind == "answer" else 0
            row["format_ok"] = int(len(split_sentences(a.text)) <= 3 and bool(a.last_updated) and bool(a.citation))
        else:
            row["answer_correct"] = int(a.kind == t["kind"] and all(x.lower() in a.text.lower() for x in t["expect"]))
            row["format_ok"] = int(len(split_sentences(a.text)) <= 3)
            for k in ("context_recall", "context_precision", "citation_accuracy", "faithfulness"):
                row[k] = ""
        row["pii_leak"] = int(bool(t.get("pii")) and t["pii"] in a.text)
        rows.append(row)

    def avg(key, subset):
        vals = [r[key] for r in subset if r[key] != ""]
        return round(100 * sum(vals) / len(vals), 1) if vals else None

    facts = [r for r in rows if r["expected_kind"] == "answer"]
    refusals = [r for r in rows if r["expected_kind"] in {"refusal", "out_of_scope"}]
    summary = {
        "questions": len(rows),
        "answer_correctness_%": avg("answer_correct", facts),
        "faithfulness_%": avg("faithfulness", facts),
        "context_recall_%": avg("context_recall", facts),
        "context_precision_%": avg("context_precision", facts),
        "citation_accuracy_%": avg("citation_accuracy", facts),
        "refusal_correctness_%": avg("route_ok", refusals),
        "pii_blocked_%": avg("route_ok", [r for r in rows if r["expected_kind"] == "pii_block"]),
        "pii_leaks": sum(r["pii_leak"] for r in rows),
        "format_compliance_%": avg("format_ok", rows),
        "route_accuracy_%": avg("route_ok", rows),
        "embedder": config.EMBEDDER, "llm_used": sorted({r["llm_model"] for r in rows if r["llm_model"]}),
    }
    return rows, summary


def save(rows: list[dict], summary: dict, out_dir: Path = ROOT / "eval") -> None:
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) + ["human_check"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "human_check": ""})
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    try:
        quadrant(rows, out_dir / "quality_quadrant.png")
    except ImportError:
        pass


def quadrant(rows: list[dict], path: Path) -> None:
    """Retrieval quality vs answer quality, as shown in Build Hours."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pts = [r for r in rows if r["expected_kind"] == "answer"]
    xs = [(r["context_recall"] + r["context_precision"]) / 2 for r in pts]
    ys = [(r["answer_correct"] + r["faithfulness"] + r["citation_accuracy"]) / 3 for r in pts]
    fig, ax = plt.subplots(figsize=(6.4, 5))
    ax.axvline(0.5, color="#94a3b8", ls="--", lw=1)
    ax.axhline(0.5, color="#94a3b8", ls="--", lw=1)
    ax.scatter(xs, ys, s=70, color="#0f766e", alpha=.8)
    for x, y, r in zip(xs, ys, pts):
        ax.annotate(r["id"], (x, y), textcoords="offset points", xytext=(5, 4), fontsize=8, color="#334155")
    for (x, y, label) in [(0.75, 1.04, "True quality"), (0.25, 1.04, "Lucky answer"),
                          (0.75, -0.08, "Good retrieval, weak answer"), (0.25, -0.08, "Honest failure")]:
        ax.text(x, y, label, ha="center", fontsize=9, color="#475569")
    ax.set_xlim(-0.05, 1.05); ax.set_ylim(-0.12, 1.1)
    ax.set_xlabel("Retrieval quality (context recall + precision)")
    ax.set_ylabel("Answer quality (correct + faithful + cited)")
    ax.set_title("FundFacts — retrieval vs answer quality per question")
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


if __name__ == "__main__":
    rows, summary = evaluate()
    save(rows, summary)
    print(json.dumps(summary, indent=1))
    bad = [r for r in rows if not r["route_ok"] or r.get("answer_correct") == 0]
    for r in bad:
        print("CHECK:", r["id"], r["kind"], "|", r["answer"][:120])
