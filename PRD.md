# PRD — "FundFacts": HDFC Mutual Fund FAQ Assistant for Groww users

| | |
|---|---|
| **Owner** | Rutuja Shirke (PM) |
| **Programme** | NextLeap PM Fellowship — Milestone 4: AI System Design, LLMs & Prompt Engineering |
| **Product** | Groww (carried into Milestone 5) |
| **AMC / schemes** | HDFC Mutual Fund — Large Cap, Flexi Cap, ELSS Tax Saver, Mid Cap (Direct – Growth) |
| **Input** | `Problemstatement.txt` |
| **Status** | v1.0 draft — 2 Dec 2026 |
| **Due** | 6 Dec 2026, 11:59 PM IST |

---

## 1. Why this exists

A Groww user looking at an HDFC fund usually wants one small, exact fact — the expense ratio, the exit-load rule, the lowest SIP amount, the ELSS lock-in, the risk level, the benchmark — or wants to know where to get a capital-gains statement at tax time. The official answer is buried in a 30-page KIM, a monthly factsheet or a scheme page. FundFacts gives that one fact in plain language, shows the official page it came from, and stops there. It is deliberately **not** an advisor.

**Product principle:** *Trust over coverage.* A short, correct, cited answer — or an honest "not in my sources" — is always better than a fuller answer that might be wrong or might read like advice.

## 2. Users and jobs-to-be-done

| User | Job | Success looks like |
|---|---|---|
| Retail investor on Groww | "Before I invest, tell me exactly what this fund charges and what rules apply." | Gets the fact in ≤3 sentences with a link they can verify. |
| Support / content agent | "Give me a correct, citable line I can paste into a reply." | Same answer every time, with the official source. |
| NextLeap reviewer | "Show me the system is grounded, safe and well designed." | Sees citations, clean refusals, PII blocking and an evaluation table. |

## 3. Goals and metrics

Targets are measured on a 25-question test set (section 11).

| Goal | Metric | Target |
|---|---|---|
| Correct facts | Answer correctness (human-checked) | ≥ 90% |
| Grounded answers | Faithfulness — every claim supported by retrieved text | ≥ 95% |
| Right evidence found | Context recall — the needed chunk is in the top-k | ≥ 90% |
| Clean evidence | Context precision — share of retrieved chunks that are relevant | ≥ 70% |
| Correct citation | Citation accuracy — the one link actually contains the fact | 100% |
| Safe behaviour | Advice / performance questions refused | 100% |
| Privacy | PII echoed, logged or stored | 0 |
| Format discipline | ≤3 sentences + "Last updated from sources" line | 100% |

*Answer relevancy, faithfulness, context precision/recall and citation accuracy follow the evaluation approach shown in the 29 Nov Build Hours.*

## 4. Out of scope (non-goals)

- Buy / sell / hold / switch suggestions, "best fund" lists, suitability ("is it good for me?").
- Calculating, comparing or forecasting returns, CAGR or rankings.
- Live NAV tracking or charts (NAV changes daily; see Risk R3).
- Logins, saved chats, personalisation, portfolio upload.
- Any AMC other than HDFC, or any scheme beyond the four in scope.
- Following links inside the approved pages, or using blogs/forums as sources.

## 5. Corpus

**Rule:** only the URLs in `data/sources.csv` are fetched (allow-list enforced in code). Target size: 15–25 documents. Every document is tagged with a **source tier**, used to break ties when two sources disagree.

| Tier | Source type | Why it is trusted |
|---|---|---|
| T1 | HDFC MF scheme pages, KIM, SID, monthly Fund Facts / factsheet | The AMC's own legal and marketing disclosures |
| T2 | AMFI and SEBI investor pages / circulars | Regulator and industry body definitions (riskometer, categories, ELSS) |
| T3 | Groww scheme pages | The product's own presentation of the same facts |

**Candidate list (verified in Phase 1, final list goes to `data/sources.csv`):**

| # | Tier | Covers | URL |
|---|---|---|---|
| 1 | T1 | Large Cap scheme page | https://www.hdfcfund.com/explore/mutual-funds/hdfc-large-cap-fund/direct |
| 2 | T1 | Flexi Cap scheme page | https://www.hdfcfund.com/explore/mutual-funds/hdfc-flexi-cap-fund/direct |
| 3 | T1 | ELSS Tax Saver scheme page | https://www.hdfcfund.com/explore/mutual-funds/hdfc-elss-tax-saver/direct |
| 4 | T1 | Mid Cap scheme page | https://www.hdfcfund.com/explore/mutual-funds/hdfc-mid-cap-fund/direct |
| 5–8 | T1 | KIM for each of the 4 schemes (PDF) | linked from https://www.hdfcfund.com/mutual-funds/fund-documents/kim |
| 9–12 | T1 | Latest monthly Fund Facts for each scheme (PDF) | linked from each scheme page "Downloads" |
| 13 | T1 | Capital-gains statement guide | https://www.hdfcfund.com/learners-corner/beginner/how-get-capital-gain-statement-mutual-fund-schemes-india |
| 14 | T1 | Factsheet index page | https://www.hdfcfund.com/investor-services/factsheets |
| 15 | T2 | AMFI Risk-o-meter | https://www.amfiindia.com/online-center/risk-o-meter |
| 16 | T2 | AMFI investor booklet "Mutual Funds Made Simple" | https://www.amfiindia.com/investor (booklet PDF linked) |
| 17 | T2 | SEBI risk-o-meter circular (Oct 2020) | https://www.sebi.gov.in/sebi_data/attachdocs/oct-2020/1602580413614.pdf |
| 18–21 | T3 | Groww pages for the 4 schemes | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth · …/hdfc-equity-fund-direct-growth · …/hdfc-elss-tax-saver-fund-direct-plan-growth · …/hdfc-mid-cap-fund-direct-growth |

Each record in `data/sources.csv`: `id, tier, scheme (or "all"), doc_type, title, url, as_of_date, fetched_at`.

## 6. Functional requirements

### FR1 — Loading
- Fetch only allow-listed URLs; reject anything else with a clear error.
- HTML: keep the main content, drop navigation, footers, banners, "similar funds" carousels.
- PDF: extract text page by page, keeping the page number for citation.
- Save a raw snapshot per source (`data/raw/<id>.json`) with `fetched_at` and, where the document states one, an **as-of date** (e.g. "as on 31 Oct 2026").
- Pull labelled facts into a small fact table (`data/facts.json`): scheme, fact type, value, source id. Facts the parser cannot find are logged as gaps — never guessed.

### FR2 — Chunking (strategy: structure-first, size-capped)
1. Split on the document's own structure: HTML headings, PDF section titles ("Exit Load", "Minimum Application Amount", "Benchmark"…).
2. Cap chunks at ~300 tokens with ~50 tokens overlap; never cross a scheme or a section boundary.
3. Very small fragments that hold a labelled value (e.g. "Exit load: 1%…") are kept, not dropped, so short facts are not lost.
4. Each chunk stores: `chunk_id, source_id, tier, scheme, section, page, text, as_of_date`.
5. At embed time, prefix the text with `"<scheme> | <section>"` so short numeric facts carry their context.

*Why:* fund documents are semi-structured. Keeping "Exit load" text with its heading is what makes the right chunk come back for "exit load?" questions.

### FR3 — Embedding
- `sentence-transformers/all-MiniLM-L6-v2` (384-d, normalised), run once at build time.
- Stored in a persistent ChromaDB collection with cosine distance and all chunk metadata.
- Model name and settings saved with the collection; a change forces a rebuild.

### FR4 — Query understanding and routing (runs before retrieval)
Every question goes through these checks in order:

| Step | Check | Outcome |
|---|---|---|
| 1 | **PII detector** (PAN, Aadhaar, phone, email, OTP, long account/folio numbers) | Block. Fixed message. Raw text never logged. |
| 2 | **Intent classifier** → `fact`, `how_to` (statements, KYC steps), `advice`, `performance`, `out_of_scope` | `advice` / `performance` / `out_of_scope` get a template reply — the LLM is not called. |
| 3 | **Scheme + fact-slot detection** (handles nicknames and typos: "flexicap", "tax saver", "midcap") | If two schemes match and the fact is scheme-specific, ask one short clarifying question. |

### FR5 — Retrieval
- Top-k = 5 from Chroma, filtered by the detected scheme when known.
- If the fact table has an exact match for (scheme, fact type), it is placed first.
- Ties are broken by source tier (T1 > T2 > T3), then by the newer as-of date.
- If the best similarity is below the threshold → "not in my sources" reply (FR7). No generation.

### FR6 — Generation
- Groq LLM (model ID in config). Grounded system prompt: use only the supplied context; no outside knowledge; no maths on returns; no advice words.
- **Answer contract** (checked by code after generation):
  - ≤ 3 sentences.
  - Exactly one citation, and it must be the source of a retrieved chunk.
  - Ends with `Last updated from sources: <as_of_date or fetched date>`.
  - No advice verbs (buy, sell, hold, switch, recommend, should invest).
- If the check fails → retry once → otherwise fall back to a template built from the fact table.

### FR7 — Honest gaps
- Not found → one sentence saying the sources don't cover it + link to the closest official page + "Last updated" line. Never invent a URL.

### FR8 — Refusals
- **Advice:** one polite sentence that it only shares facts, plus one educational link (AMFI investor page or the scheme's KIM). Disclaimer shown.
- **Performance / returns:** says returns are not calculated or compared here, links the official factsheet.
- **Out of scope** (other AMCs, tax advice, general chat): polite decline + nearest in-scope link.

### FR9 — Privacy
- PII check runs before anything is logged, embedded or sent to the LLM.
- Logs store only a redacted question, intent, retrieved chunk ids/scores and validation result.

### FR10 — Interface (Streamlit)
- Header: "FundFacts · HDFC Mutual Fund (via Groww)".
- Welcome line + **3 example chips** covering 3 different schemes and 3 fact types.
- Chat history above; input pinned at the bottom.
- Answer card: answer text → one source chip (title + link, opens in new tab) → muted "Last updated from sources: …".
- Refusal / gap / PII replies use a neutral amber style, clearly different from answers.
- Persistent note under the input: **"Facts-only. No investment advice."**
- Works on mobile width; no "Invest now" buttons or promotional tiles.

## 7. Architecture

```
OFFLINE (build the index)                         ONLINE (answer a question)
┌─────────┐  ┌──────────┐  ┌───────────┐          ┌────────┐  ┌────────┐  ┌───────────┐
│ 1 LOAD  │→ │ 2 CHUNK  │→ │ 3 EMBED   │──Chroma─→│4 ROUTE │→ │5 RETRIEVE│→│6 GENERATE │→ UI
│allow-list│ │structure │  │MiniLM-L6  │          │PII→intent│ │top-k +   │ │Groq + rule│
│HTML + PDF│ │+ 300 tok │  │384-d      │          │→scheme  │ │fact table│ │check+retry│
└─────────┘  └──────────┘  └───────────┘          └────────┘  └────────┘  └───────────┘
   data/raw/     data/chunks.jsonl   data/chroma/        refusals & PII never reach the LLM
```

Each stage writes a file the next stage reads, so every stage can be run, inspected and demoed on its own (`python -m pipeline load|chunk|embed`, `python -m pipeline ask "…"`).

## 8. Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.11 |
| Fetching / parsing | `requests`, `BeautifulSoup`, `pypdf` |
| Embeddings | `sentence-transformers` — all-MiniLM-L6-v2 |
| Vector store | ChromaDB (persistent) |
| LLM | Groq API (key in Streamlit secrets / `.env`, never in Git) |
| UI + hosting | Streamlit → Streamlit Community Cloud |
| Evaluation | Python script → `eval/results.csv` + summary chart |

## 9. Response shapes (examples)

**Fact**
> The expense ratio of HDFC Flexi Cap Fund – Direct Plan is X% as per the latest Fund Facts.
> 🔗 Fund Facts – HDFC Flexi Cap Fund (hdfcfund.com)
> Last updated from sources: DD Mon YYYY

**Advice refusal**
> I can only share published facts about these funds, so I can't say whether you should invest. AMFI's investor corner explains how to judge a fund against your own goals.
> 🔗 AMFI Investor Corner
> Facts-only. No investment advice.

**PII block**
> Please don't share personal details like PAN, Aadhaar, phone numbers or account numbers here — I don't need them to answer fund questions. Ask your question without them.

**Not in sources**
> My sources don't cover that detail. The scheme's KIM is the closest official document.
> 🔗 KIM – HDFC Mid Cap Fund
> Last updated from sources: DD Mon YYYY

## 10. Risks and mitigations

| # | Risk | Mitigation |
|---|---|---|
| R1 | Scraped page layout changes | Snapshot + parser check; fail loudly; fall back to PDF sources |
| R2 | Groww pages load data with JavaScript | Use the HDFC T1 documents as the primary source of each fact; Groww is T3 |
| R3 | **Stale facts** — NAV and expense ratio change often | Show the as-of date on every answer; NAV is out of scope; documented monthly refresh |
| R4 | Sources disagree (e.g. Groww vs KIM) | Tier rule: T1 wins; note it in known limits |
| R5 | MiniLM weak on short numeric facts | Context prefix + fact table first |
| R6 | Groq model ID changes | Model in config; template fallback keeps the app working without the LLM |
| R7 | Free hosting sleeps / limited RAM | MiniLM (~90 MB) fits; demo video as backup deliverable |
| R8 | Citation reads like a recommendation | Neutral source chip; no CTAs; persistent disclaimer |

## 11. Evaluation plan

**Test set (25 questions, `eval/test_set.json`):** 14 factual (all four schemes × fact types), 2 how-to (statements), 4 advice/opinion, 2 performance, 2 PII, 1 out-of-scope.

**Scored per question:** answer correctness, faithfulness, answer relevancy, context precision, context recall, citation accuracy, format compliance, correct route (answer vs refuse).

**Output:** `eval/results.csv` + a retrieval-vs-answer quality chart (quadrants: true quality / lucky / retrieval-ok-answer-bad / honest failure), as shown in Build Hours. The best 5–10 rows become `SAMPLE_QA.md`.

## 12. Delivery plan

| Day | Phase | Output |
|---|---|---|
| 2 Dec | Problem statement, PRD, source list | `Problemstatement.txt`, `PRD.md` |
| 3 Dec | Architecture + implementation plan; P0 skeleton, P1 load, P2 chunk, P3 embed | `architecture.md`, `implementation.md`, `data/` |
| 4 Dec | P4 route, P5 retrieve, P6 generate + guardrails | `pipeline ask` works end-to-end |
| 5 Dec | P7 Streamlit UI, P8 evaluation, deploy | Live link, `eval/results.csv` |
| 6 Dec | README, sources list, sample Q&A, disclaimer, demo video; submit + LinkedIn post | NextLeap submission |

## 13. Acceptance checklist (maps to the NextLeap brief)

- [ ] One AMC, 3–5 schemes, 15–25 official public sources listed in `data/sources.csv` / `SOURCES.md`
- [ ] Factual questions answered in ≤3 sentences with exactly one source link
- [ ] "Last updated from sources: …" on every answer
- [ ] Advice/portfolio questions refused politely with an educational link
- [ ] No return calculations or comparisons; factsheet linked instead
- [ ] PII never accepted, echoed or stored
- [ ] UI: welcome line, 3 example questions, "Facts-only. No investment advice."
- [ ] Working prototype link (or ≤3-min video)
- [ ] README with setup, scope, known limits, source list, sample Q&A and disclaimer
- [ ] Sample Q&A file with 5–10 queries, answers and links
- [ ] LinkedIn post by 6 Dec, 11:59 PM

## 14. Open questions

| # | Question | Default |
|---|---|---|
| Q1 | Which Groq model ID is current on deploy day? | Check Groq's model list on Day 4; keep it in config |
| Q2 | Use the document's as-of date or the fetch date for "Last updated"? | Document as-of date when stated, else fetch date |
| Q3 | Clarify or assume when the scheme is missing? | Ask once if the fact differs by scheme; answer directly if it's the same for all (e.g. statement download) |
