# Architecture — FundFacts

Derived from `PRD.md`. This document fixes the modules, the data that flows between them, and the rules each stage enforces.

## 1. Two paths

| Path | When it runs | Stages | Output |
|---|---|---|---|
| **Index path** (offline) | Once at build time, and again on app start if the index is missing | Load → Chunk → Embed | `data/docs.jsonl`, `data/facts.json`, `data/chunks.jsonl`, `data/chroma/` |
| **Question path** (online) | Every user question | Route → Retrieve → Generate → Validate | `Answer` object rendered by the UI |

```mermaid
flowchart LR
  subgraph Index path
    S[data/sources.csv<br/>allow-list] --> L[1 Load<br/>clean + facts]
    L --> D[(docs.jsonl<br/>facts.json)]
    D --> C[2 Chunk<br/>section-first]
    C --> CH[(chunks.jsonl)]
    CH --> E[3 Embed<br/>all-MiniLM-L6-v2]
    E --> V[(ChromaDB)]
  end
  subgraph Question path
    Q[User question] --> R[4 Route<br/>PII → intent → slots]
    R -- refuse / block / clarify --> T[Template reply<br/>no LLM call]
    R -- fact / how-to --> RT[5 Retrieve<br/>fact table + top-k]
    V --> RT
    D --> RT
    RT -- weak evidence --> G0[Not-in-sources reply]
    RT --> G[6 Generate<br/>Groq, grounded prompt]
    G --> VAL[Validate<br/>≤3 sentences, numbers in context,<br/>no advice words]
    VAL -- fail twice --> F[Template from fact table]
    VAL --> A[Answer + 1 citation<br/>+ Last updated]
    F --> A
    T --> UI[Streamlit UI]
    G0 --> UI
    A --> UI
  end
```

## 2. Modules (`fundfacts/`)

| Module | Stage | Responsibility |
|---|---|---|
| `config.py` | — | Paths, model names, thresholds, scheme aliases, fact-type keywords |
| `sources.py` | — | Reads `data/sources.csv`; the only list of allowed URLs |
| `load.py` | 1 | Reads each snapshot (or re-fetches live with `--live`), removes performance/NAV-history blocks, extracts labelled facts |
| `chunk.py` | 2 | Splits docs into section-aware chunks (~300 tokens, 50 overlap) with metadata |
| `embed.py` | 3 | Embeds chunks with MiniLM and writes the Chroma collection |
| `router.py` | 4 | PII detection, intent classification, scheme and fact-type detection |
| `retrieve.py` | 5 | Fact-table lookup + vector search, tier/date tie-break, threshold |
| `generate.py` | 6 | Groq call, grounded prompt, validation, retry, template fallback |
| `assistant.py` | — | Orchestrates the question path and returns an `Answer` |
| `__main__.py` | — | CLI: `check`, `load`, `chunk`, `embed`, `build`, `ask` |
| `app.py` (root) | UI | Streamlit chat interface |

## 3. Data contracts

**Doc** (`data/docs.jsonl`, one per source)
`{id, tier, scheme, doc_type, title, url, as_of_date, text}`

**Fact** (`data/facts.json`)
`{scheme, fact_type, value, source_id, url, title, tier, as_of_date}`
Fact types: `expense_ratio, exit_load, min_sip, min_lumpsum, lock_in, riskometer, benchmark, fund_manager`.

**Chunk** (`data/chunks.jsonl`)
`{chunk_id, source_id, tier, scheme, section, fact_type, text, url, title, as_of_date, n_tokens}`

**Answer** (returned to UI)
`{kind, text, citation:{title,url} | null, last_updated | null, route, debug}`
`kind ∈ answer | refusal | pii_block | not_found | clarify | out_of_scope`

## 4. Key rules and where they live

| Rule | Enforced in |
|---|---|
| Only allow-listed URLs are fetched | `sources.py`, `load.py` |
| Returns / NAV history never enter the index | `load.py` cleaning rules |
| PII never logged, embedded or sent to the LLM | `router.py` runs first; `assistant.py` logs only redacted text |
| Advice / performance / out-of-scope never reach the LLM | `router.py` → template replies |
| Citation is chosen by code, never by the LLM | `retrieve.py` picks the best evidence; `generate.py` attaches it |
| ≤3 sentences, numbers must exist in context, no advice verbs | `generate.py` validator |
| Conflicting sources: T1 > T2 > T3, then newer as-of date | `retrieve.py` |

## 5. Deployment

- Streamlit Community Cloud runs `app.py`. On first start it builds the Chroma index from `data/chunks.jsonl` (≈ seconds on CPU) and caches it.
- `GROQ_API_KEY` and optional `GROQ_MODEL` live in Streamlit **Secrets**, never in Git.
- If Groq is unavailable, answers fall back to templates from the fact table / extractive sentences, so the app never breaks during a demo.
