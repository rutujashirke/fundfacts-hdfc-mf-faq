"""FundFacts — Streamlit chat UI (Phase 7)."""
from __future__ import annotations

import html

import streamlit as st

from fundfacts import config

st.set_page_config(page_title="FundFacts · HDFC MF facts", page_icon="📘", layout="centered")

ACCENT = "#0f766e"
st.markdown(f"""
<style>
  .block-container {{ max-width: 760px; padding-top: 1.6rem; padding-bottom: 7rem; }}
  .ff-header {{ display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }}
  .ff-title {{ font-size: 1.45rem; font-weight: 700; color:#0f172a; margin:0; }}
  .ff-sub {{ color:#475569; font-size:.92rem; margin-top:2px; }}
  .ff-badge {{ border:1px solid {ACCENT}33; background:{ACCENT}12; color:{ACCENT}; border-radius:999px;
               padding:4px 12px; font-size:.8rem; font-weight:600; white-space:nowrap; }}
  .ff-welcome {{ background:#f8fafc; border:1px solid #e2e8f0; border-radius:14px; padding:16px 18px; margin:14px 0 6px; }}
  .ff-welcome b {{ color:#0f172a; }}
  .ff-source {{ display:inline-flex; align-items:center; gap:6px; margin-top:8px; padding:6px 10px; border-radius:10px;
                border:1px solid #cbd5e1; background:#fff; font-size:.86rem; text-decoration:none !important; color:#0f172a !important; }}
  .ff-source:hover {{ border-color:{ACCENT}; }}
  .ff-updated {{ color:#64748b; font-size:.78rem; margin-top:6px; }}
  .ff-note {{ border-left:4px solid #d97706; background:#fffbeb; border-radius:8px; padding:10px 12px; color:#78350f; }}
  .ff-disclaimer {{ text-align:center; color:#64748b; font-size:.78rem; }}
  div[data-testid="stButton"] button {{ border-radius:999px; border:1px solid #cbd5e1; font-size:.86rem; }}
  div[data-testid="stButton"] button:hover {{ border-color:{ACCENT}; color:{ACCENT}; }}
</style>
""", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Preparing the fund documents (first start takes about a minute)…")
def warm_up():
    """Builds the Chroma index from data/chunks.jsonl if it is not there yet, and loads the model."""
    from fundfacts.embed import get_collection

    return get_collection().count()


def render(ans) -> None:
    if ans.kind == "answer":
        st.markdown(ans.text)
    else:
        st.markdown(f'<div class="ff-note">{html.escape(ans.text)}</div>', unsafe_allow_html=True)
    if ans.citation:
        st.markdown(f'<a class="ff-source" href="{html.escape(ans.citation["url"])}" target="_blank" '
                    f'rel="noopener">🔗 {html.escape(ans.citation["title"])} ↗</a>', unsafe_allow_html=True)
    if ans.last_updated and ans.kind == "answer":
        st.markdown(f'<div class="ff-updated">Last updated from sources: {html.escape(ans.last_updated)}</div>',
                    unsafe_allow_html=True)
    elif ans.kind in {"refusal", "out_of_scope"}:
        st.markdown(f'<div class="ff-updated">{config.DISCLAIMER}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- header
st.markdown(f"""
<div class="ff-header">
  <div>
    <p class="ff-title">📘 FundFacts</p>
    <div class="ff-sub">HDFC Mutual Fund scheme facts for Groww users · answers only from official documents</div>
  </div>
  <span class="ff-badge">✓ {config.DISCLAIMER}</span>
</div>
""", unsafe_allow_html=True)

n = warm_up()

# ---------------------------------------------------------------- evaluation view (?eval=1)
if st.query_params.get("eval") == "1":
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    from eval.run_eval import evaluate

    st.subheader("Evaluation run (26-question test set)")
    with st.spinner("Running every test question through the live pipeline…"):
        rows, summary = evaluate()
    st.json(summary)
    st.dataframe(rows, use_container_width=True)
    st.markdown("#### Every answer, in full")
    for r in rows:
        flags = [k for k in ("route_ok", "answer_correct", "faithfulness", "citation_accuracy", "format_ok")
                 if r.get(k) == 0]
        status = "⚠️ " + ", ".join(flags) if flags else "✅"
        st.markdown(f"**{r['id']}** {status} — _{html.escape(r['question'])}_  \n"
                    f"→ [{r['kind']}] {html.escape(r['answer'])}  \n"
                    f"<small>cited: {r['citation'] or '—'} · llm: {r['llm_model'] or 'off'} · "
                    f"fallback: {r['fallback'] or '—'}{(' · llm errors: ' + html.escape(r['llm_errors'])) if r.get('llm_errors') else ''}</small>", unsafe_allow_html=True)
    import csv
    import io

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(rows)
    st.download_button("Download results.csv", buf.getvalue(), "results.csv", "text/csv")
    st.download_button("Download summary.json", json.dumps(summary, indent=1), "summary.json", "application/json")
    st.stop()

if "history" not in st.session_state:
    st.session_state.history = []          # list of (question, Answer)

EXAMPLES = ["What is the expense ratio of HDFC Flexi Cap Fund?",
            "What is the lock-in period of HDFC ELSS Tax Saver?",
            "What is the exit load of HDFC Mid Cap Fund?"]

if not st.session_state.history:
    st.markdown("""
<div class="ff-welcome">
  <b>Hi! Ask me a factual question about four HDFC Mutual Fund schemes</b> — Large Cap, Flexi Cap, ELSS Tax Saver
  and Mid Cap (Direct Plans). I answer in three sentences or fewer and always show the official page I used.
</div>""", unsafe_allow_html=True)
    st.caption("Try one of these:")
    cols = st.columns(3)
    for col, ex in zip(cols, EXAMPLES):
        if col.button(ex, use_container_width=True):
            st.session_state.pending = ex
            st.rerun()

for q, ans in st.session_state.history:
    with st.chat_message("user"):
        st.markdown(html.escape(q) if ans.kind != "pii_block" else "_(message hidden — it contained personal details)_")
    with st.chat_message("assistant", avatar="📘"):
        render(ans)

question = st.chat_input("Ask about expense ratio, exit load, minimum SIP, lock-in, riskometer…")
question = question or st.session_state.pop("pending", None)

if question:
    from fundfacts.assistant import ask

    with st.chat_message("user"):
        st.markdown(html.escape(question))
    with st.chat_message("assistant", avatar="📘"):
        with st.spinner("Looking it up in the official documents…"):
            ans = ask(question)
        render(ans)
    st.session_state.history.append((question, ans))
    if ans.kind == "pii_block":
        st.rerun()   # re-draw so the personal details disappear from the chat

try:  # keep the disclaimer pinned under the input box
    with getattr(st, "bottom", None) or st._bottom:
        st.markdown(f'<div class="ff-disclaimer">{config.DISCLAIMER} · Sources: HDFC Mutual Fund, AMFI, SEBI and '
                    f'Groww public pages · Student project, not affiliated with Groww or HDFC.</div>',
                    unsafe_allow_html=True)
except Exception:
    st.caption(config.DISCLAIMER)

with st.sidebar:
    st.markdown("### About FundFacts")
    st.write("A retrieval-augmented (RAG) prototype built for the NextLeap PM Fellowship, Milestone 4.")
    st.markdown("- **Schemes:** HDFC Large Cap, Flexi Cap, ELSS Tax Saver, Mid Cap (Direct)\n"
                f"- **Sources:** 18 official pages (HDFC MF, AMFI, SEBI, Groww)\n- **Indexed chunks:** {n}\n"
                "- **Won't do:** advice, return calculations, or accept personal data")
    if st.button("Clear chat"):
        st.session_state.history = []
        st.rerun()
