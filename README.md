# 📘 FundFacts — facts-only FAQ assistant for HDFC Mutual Fund schemes (Groww)

**NextLeap PM Fellowship · Milestone 4 — AI System Design, LLMs & Prompt Engineering**
Built by **Rutuja Shirke**

FundFacts answers short factual questions about four HDFC Mutual Fund schemes — expense ratio, exit load, minimum SIP, lock-in, riskometer, benchmark, fund manager and how to get statements — using **only official public documents**. Every answer is at most 3 sentences, shows **one source link**, and ends with **"Last updated from sources"**. It never gives investment advice.

- **Live app:** https://fundfacts-hdfc.streamlit.app
- **Code:** https://github.com/rutujashirke/fundfacts-hdfc-mf-faq
- **Product:** Groww · **AMC:** HDFC Mutual Fund
- **Schemes:** HDFC Large Cap Fund, HDFC Flexi Cap Fund, HDFC ELSS Tax Saver Fund, HDFC Mid Cap Fund (Direct – Growth)

---

## Disclaimer used in the UI

> **Facts-only. No investment advice.**
> Sources: HDFC Mutual Fund, AMFI, SEBI and Groww public pages · Student project, not affiliated with Groww or HDFC.

---

## How it works

```
OFFLINE (index)                                  ONLINE (each question)
Load  ─▶ Chunk ─▶ Embed ─▶ ChromaDB      Route ─▶ Retrieve ─▶ Generate ─▶ Validate ─▶ Answer
18 allow-listed  section-first  all-MiniLM-L6-v2   PII → intent   fact table   Groq LLM    ≤3 sentences
sources, returns ~300 tokens    384-d, cosine      → scheme/fact  + top-k      grounded    numbers must
& NAV stripped                                     refusals never              prompt      exist in context
                                                   reach the LLM                            1 citation by code
```

| Stage | What it does | Command |
|---|---|---|
| 1 Loading | Reads the 18 allow-listed sources, removes returns/NAV history, extracts a fact table (`data/facts.json`) | `python -m fundfacts load` |
| 2 Chunking | Splits by the document's own headings, then packs to ≤300 tokens with 50-token overlap; never mixes sources or sections | `python -m fundfacts chunk` |
| 3 Embedding | all-MiniLM-L6-v2 → persistent ChromaDB collection (cosine) | `python -m fundfacts embed` |
| 4 Routing | Blocks PII first; sends advice / performance / out-of-scope questions to fixed replies; detects scheme + fact (handles "flexicap", "tax saver", "midcap") | — |
| 5 Retrieval | Exact fact-table match + vector top-5; tie-break by source tier (HDFC > AMFI/SEBI > Groww) then newest date; below threshold → "not in my sources" | `python -m fundfacts ask "…" --debug` |
| 6 Generation | Groq LLM with a grounded prompt; code validates (≤3 sentences, no advice words, every number must appear in the context), retries once, then falls back to a template | `python -m fundfacts ask "…"` |

Design documents: [`Problemstatement.txt`](Problemstatement.txt) → [`PRD.md`](PRD.md) → [`architecture.md`](architecture.md) → [`implementation.md`](implementation.md).

### Key product decisions
- **Trust over coverage.** An honest "my sources don't cover that" beats a guess.
- **The citation is chosen by code, not the LLM** — so the link can never be invented.
- **Returns and NAV history are removed at loading time**, so the assistant cannot quote performance even by accident.
- **Source tiers** settle conflicts. Example: the KIM shows the *audited FY 2025-26* expense ratio (Flexi Cap 0.70%) while the scheme page shows the *current* TER (0.74%); the assistant cites the newer official figure.
- **Ask, don't assume.** "What is the exit load?" gets a one-line clarifying question, because the answer differs by scheme (ELSS: Nil; others: 1% within 1 year).
- **Works without the LLM.** If Groq is down, answers come from the fact table or short hand-checked templates, so the demo never breaks.

---

## Scope

| In scope | Out of scope |
|---|---|
| Expense ratio (TER), exit load, minimum SIP / lump sum, lock-in, riskometer, benchmark, fund manager, capital-gains and account statements, riskometer / ELSS / SIP definitions | Buy/sell/hold or "which is better", returns or CAGR, NAV, other AMCs or other HDFC schemes, tax advice, anything needing personal data |

## Sources

18 official pages — 9 from HDFC Mutual Fund (4 scheme pages, 4 KIMs, 1 investor guide), 5 from AMFI/SEBI, 4 from Groww. Full list with dates: **[SOURCES.md](SOURCES.md)** (machine-readable: `data/sources.csv`).

## Sample Q&A

See **[SAMPLE_QA.md](SAMPLE_QA.md)** — 10 real questions with the assistant's answers and links.

## Evaluation

26-question test set (`eval/test_set.json`): 17 factual/how-to, 6 advice/performance, 2 PII, 1 out-of-scope. Metrics follow the Build Hours approach: answer correctness, faithfulness, context recall, context precision, citation accuracy, refusal correctness, PII leaks, format compliance.

```bash
python eval/run_eval.py     # writes eval/results.csv, eval/summary.json, eval/quality_quadrant.png
```

**Results on the deployed app (2 Dec 2026 — all-MiniLM-L6-v2 + ChromaDB + Groq qwen3.8-27b; every factual answer written by the LLM and validated):**

| Metric | Score |
|---|---|
| Answer correctness (17 factual / how-to questions) | 100% |
| Faithfulness (every number in the answer is in the cited source) | 100% |
| Context recall (right source in top-5) | 100% |
| Context precision (share of top-5 from the right sources) | 89.4% |
| Citation accuracy | 100% |
| Refusal correctness (advice, returns, out-of-scope) | 100% |
| PII blocked / PII leaks | 100% / 0 |
| Format compliance (≤3 sentences, source, last-updated line) | 100% |

Full numbers: [`eval/summary.json`](eval/summary.json). Anyone can re-run the whole test set on the live app at **https://fundfacts-hdfc.streamlit.app/?eval=1** (download `results.csv` from that page).

---

## Run it locally

```bash
git clone <this repo> && cd hdfc-mf-faq
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                    # add your GROQ_API_KEY (free at console.groq.com)
python -m fundfacts check                               # P0: allow-list + snapshots
python -m fundfacts build                               # P1–P3: load, chunk, embed
python -m fundfacts ask "What is the exit load of HDFC Mid Cap Fund?" --debug
streamlit run app.py
pytest -q                                               # 42 tests
```

`python -m fundfacts load --live` re-fetches the same 18 allow-listed URLs instead of using the saved snapshots.

### Deploy (Streamlit Community Cloud)
1. New app → this repo → `app.py`.
2. **Settings → Secrets:** `GROQ_API_KEY = "…"` (optional `GROQ_MODEL = "…"`).
3. First start builds the vector index from `data/chunks.jsonl` (about a minute).

---

## Known limits

- **Snapshot in time.** Facts are as of the dates shown (scheme pages 1 Dec 2026, KIMs 25 Nov 2026). Expense ratios change; re-run `load --live` + `build` monthly.
- **NAV is not answered** — it changes every business day; the assistant links the scheme page instead.
- **KIM PDFs** were captured as section extracts (exit load, minimum amounts, lock-in, TER, statements); the full SID/KIM text is not indexed.
- **Fund managers** differ slightly between sources (the KIM lists co-managers added in Sept 2026); the scheme page is cited.
- **Rule-based routing** catches common phrasings of advice, returns and PII; unusual wording may slip through to retrieval, where the grounded prompt and validator still block advice and invented numbers.
- **English only.** Hinglish questions may be misunderstood.
- **Four schemes only;** other HDFC schemes and other AMCs get a polite out-of-scope reply.

## Repository layout

```
app.py                  Streamlit UI
fundfacts/              config, sources, load, chunk, embed, router, retrieve, generate, assistant, CLI
data/sources.csv        the allow-list (18 URLs)
data/raw/               captured source snapshots
data/docs.jsonl · facts.json · chunks.jsonl   outputs of stages 1–2
eval/                   test set, runner, results
tests/                  42 pytest checks
PRD.md · architecture.md · implementation.md · Problemstatement.txt
```
