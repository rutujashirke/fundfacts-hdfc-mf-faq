# Implementation plan — FundFacts

Built phase by phase from `architecture.md`. Each phase has one command and one exit check; the next phase starts only when the check passes.

| Phase | Build | Command | Exit check |
|---|---|---|---|
| P0 | Project skeleton, config, allow-list | `python -m fundfacts check` | 18 sources listed, all snapshots present, a URL not in the list is rejected |
| P1 | **Loading** — clean snapshots, extract facts | `python -m fundfacts load` | `docs.jsonl` has 18 docs; no "Scheme Returns" / NAV-history lines; ≥ 28 facts covering 4 schemes × 7 fact types |
| P2 | **Chunking** | `python -m fundfacts chunk` | Every chunk ≤ 300 tokens, belongs to one source and one section; exit-load text stays with its heading |
| P3 | **Embedding** | `python -m fundfacts embed` | Chroma count = chunk count; embedding model name stored in collection metadata |
| P4 | **Routing** (PII → intent → slots) | `pytest tests/test_router.py` | PAN / Aadhaar / phone / email / OTP blocked; advice & performance prompts routed to refusal; "flexicap", "tax saver", "midcap" resolve |
| P5 | **Retrieval** | `python -m fundfacts ask "exit load of mid cap?" --debug` | Right scheme + fact first; weak queries return not-found |
| P6 | **Generation + validation** | `python -m fundfacts ask "…"` | ≤3 sentences, one allow-listed citation, "Last updated from sources" line; works with and without `GROQ_API_KEY` |
| P7 | **UI** | `streamlit run app.py` | Welcome line, 3 example chips, bottom input, source chip, amber refusals, persistent disclaimer, mobile width OK |
| P8 | **Evaluation** | `python eval/run_eval.py` | `eval/results.csv` + summary meet PRD §3 targets; chart saved |
| P9 | **Docs & delivery** | — | README, SOURCES.md, SAMPLE_QA.md, disclaimer; deployed link; demo |

## Shared conventions

- Python 3.11+, code in `fundfacts/`, UI in `app.py`, tests in `tests/`.
- All paths come from `fundfacts/config.py`; nothing is hard-coded elsewhere.
- Generated files live in `data/` (`chroma/` is git-ignored and rebuilt on start).
- Secrets: `.env` locally, Streamlit Secrets in the cloud; `.env` is git-ignored.
- Logs never contain raw user text — only the redacted version.

## Phase notes

**P1 cleaning rules** — drop lines between "NAV and Historical Performance" and "Fund Managers"; drop "Returns / since inception" blocks, return-calculator and rankings tables; keep the AUM line only as context, not as a fact.

**P1 fact extraction** — label/value pairs on HDFC scheme pages (`Riskometer`, `Min SIP`, `TER`, `Lock in`, `Benchmark`, `Exit Load`, `Fund Managers`); KIM lines (`Minimum application amount`, `Lock-in`, `Exit load`). Unmatched facts are written to `data/fact_gaps.json`, never guessed.

**P2 chunking** — split on known section headings; then pack paragraphs up to 300 tokens with 50-token overlap; prefix `"<Scheme> | <Section>"` at embed time.

**P5 ranking** — score = cosine similarity; +0.15 if chunk fact_type matches the question's fact type; +0.10 if scheme matches; tier bonus T1 0.05 / T2 0.03 / T3 0. Threshold 0.35 (tuned on the test set).

**P6 prompt** — system prompt fixes role, rules and output length; user message carries the question and numbered context snippets. Validator: sentence count, every number in the answer must appear in the context, no advice verbs, no URLs in the body. One retry with the failure reason, then template.
