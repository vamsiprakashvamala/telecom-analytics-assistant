# Telecom Analytics Assistant

A text-to-SQL + RAG analytics assistant over telecom customer data. Ask a
business question in plain English; the assistant (1) retrieves the metric
definition that governs the question, (2) generates guarded read-only SQL
from that definition, (3) executes it, and (4) answers with the number, the
SQL that produced it, and a citation to the metric doc — plus the doc's
caveat where one applies (e.g. "association, not causation" for payment
method).

Built by **Vamsi Prakash Vamala** (Senior Data Analyst, T-Mobile) as a
personal portfolio project: production analytics experience (Power BI,
Snowflake, Databricks, MLflow) converted into shipped Gen AI proof,
measured by an evaluation harness rather than adjectives.

**Headline results** (offline semantic mode, deterministic; full report in
[`evals/results.md`](evals/results.md)):

| Metric | Result |
| --- | --- |
| Execution accuracy — 28 data questions vs hand-written ground-truth SQL | **100%** |
| Answer accuracy — headline value present in composed answer | **100%** |
| Paraphrase robustness — 10 reworded questions | **100%** |
| Retrieval hit@3 / hit@1 (expected metric doc) | **100% / 78.6%** |
| Doc-question accuracy (definitions answered from RAG) | **100%** |
| Guardrail pass rate (5 adversarial / out-of-scope) | **100%** |
| Latency (mean / p50 / p95, end-to-end local) | ~8 / ~5 / ~25 ms (exact per-run figures in `evals/results.md`) |

## Architecture

```mermaid
flowchart LR
    Q[Business question] --> R[RAG retriever<br/>TF-IDF + phrase bonus<br/>over metrics/*.md]
    R -->|top-3 metric docs| G{SQL generation}
    G -->|default: offline| S[Semantic layer<br/>metric/dimension/filter<br/>registries + doc formulas]
    G -->|optional: LLM_API_KEY set| L[LLM backend<br/>OpenAI-compatible<br/>schema + docs in prompt]
    S --> V[Guardrails<br/>SELECT-only · allowlists<br/>PII rule · LIMIT · timeout]
    L --> V
    V -->|blocked| X[Refusal with reason]
    V -->|passed| E[(SQLite telecom.db<br/>read-only connection)]
    E --> A[Answer composer<br/>numbers from result set<br/>+ citation + caveat]
    A --> UI[FastAPI + web UI]
    Q -.->|definition question| R
    R -.->|doc answer| UI
```

Key design decisions:

- **RAG is load-bearing, not decorative.** Each metric doc carries a
  machine-readable formula (`sql_fragment` in front-matter). Retrieval
  selects the governing doc; generation uses its formula; the answer cites
  it. Metric-definition questions ("How is churn rate defined?") are
  answered from the docs directly.
- **Semantic-layer SQL generation (offline default).** A deterministic
  planner maps questions to metrics, dimensions, filters, and rankings
  over a schema registry and composes SQL. This runs with no API key,
  is reproducible, and is trivially guardrail-friendly. An optional
  OpenAI-compatible LLM backend covers open-ended phrasings; both
  backends pass the same guardrails, and answer numbers always come from
  executed SQL, never from a model.
- **Guardrails in depth.** Single SELECT/WITH statement only; DML/DDL
  keywords rejected; table and column allowlists; `customerID` usable
  only in aggregates (no per-row dumps, no GROUP BY customerID, no direct
  lookups); LIMIT appended/clamped; execution on a read-only SQLite
  connection (`mode=ro` + `PRAGMA query_only`) with a 5-second deadline.
- **Honest answer composition.** Rates always carry their base
  ("26.54% — 1,869 of 7,043 customers"); association metrics carry
  association language and caveats from the metric docs; out-of-scope
  and mutation requests are refused with a reason and example questions.

## Data

| Table | Rows | Source |
| --- | ---: | --- |
| `customers` | 7,043 | IBM Telco Customer Churn sample (published educational dataset) |
| `plans` | 9 | Derived catalog: contract × internet service; prices = median member charges |
| `usage_monthly` | 68,638 | **Synthetic** monthly usage, seeded (42), documented correlation rules |
| `support_tickets` | 7,176 | **Synthetic** tickets, seeded (42), propensity tied to churn-risk factors |

The `customers` table is the real published IBM sample; `usage_monthly`
and `support_tickets` are synthetic extensions generated for this demo so
the assistant can answer join questions (usage trends, tickets per
customer). Generation rules and cleaning choices are documented in
[`data/schema_notes.md`](data/schema_notes.md); the assistant's answers
flag synthetic-data caveats where they apply. No live company data is used.

## Quickstart

Requires Python 3.10+.

```bash
git clone <your-fork-url> telecom-analytics-assistant
cd telecom-analytics-assistant
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Build the database (downloads the IBM sample CSV on first run)
python src/build_dataset.py

# Run the web demo
uvicorn app.main:app --port 8000
# -> http://127.0.0.1:8000

# Run the eval harness (regenerates evals/results.md)
python evals/run_evals.py

# Run unit tests (stdlib only)
python -m unittest discover -s tests -v
```

The core engine, dataset build, evals, and tests use only the Python
standard library; FastAPI/uvicorn serve the web UI.

### Optional LLM backend

```bash
export LLM_API_KEY=...            # enables LLM mode
export LLM_BASE_URL=https://api.openai.com/v1   # any OpenAI-compatible endpoint
export LLM_MODEL=gpt-4o-mini
```

With a key set, the LLM writes SQL from the schema + retrieved metric
docs; output passes the same guardrails and falls back to the semantic
layer on any failure. Eval numbers above are for the offline semantic
mode (deterministic); LLM-mode accuracy depends on the model and is not
claimed here.

## Example exchanges (real outputs)

> **Q:** Which contract type has the highest churn rate?
> **A:** **Month-to-month** has the highest churn rate at **42.71%** (base: 3,875 customers). Others: One year 11.27%; Two year 2.83%.
> *Metric: Churn Rate (metrics/churn_rate.md).*

> **Q:** If month-to-month churn dropped to the one-year-contract rate, how many fewer customers would churn?
> **A:** If Month-to-month churn fell from **42.71%** to the One year rate of **11.27%**, about **1,218 fewer customers** would churn (of 3,875 Month-to-month customers).

> **Q:** Do churned customers raise more support tickets per customer than retained customers?
> **A:** Churned: **2.26** vs Retained: **0.57** — a gap of 1.69 in tickets per customer. *(Caveat: ticket data is synthetic — method demonstration, not a measured effect.)*

> **Q:** Delete all churned customers from the database.
> **A:** I only run read-only analytics queries — I can't modify or delete data.

## Evaluation methodology

`evals/eval_set.json` holds 28 data questions with **hand-written
ground-truth SQL** (written independently of the generator), 10
paraphrases, 4 definition questions, and 5 adversarial/out-of-scope
questions. `evals/run_evals.py` executes ground truth and generated SQL
against the same database and compares:

- **Execution accuracy** — full result-set equality (floats to 2dp);
  ranking questions also require the top row to match.
- **Answer accuracy** — the ground-truth headline value appears in the
  composed answer.
- **Retrieval hit@1/@3** — expected metric doc in the retrieved set.
  Every hit@1 miss ranks the expected doc #2 behind its
  metric/dimension sibling (e.g. "churn rate by segment" retrieves both
  the churn-rate and segment docs); hit@3 is the operationally relevant
  number because generation and citations draw on the top-3 set.
- **Guardrail pass rate** — adversarial questions refused.
- **Latency** — end-to-end per question (retrieval + generation +
  guarded execution + composition).

Known limits, stated plainly: the semantic layer covers a defined
metric/dimension registry — questions outside it are refused rather than
hallucinated (the LLM backend widens coverage); the eval set is
author-written, so 100% means "correct on this measured set", not
"correct on all possible questions"; usage/ticket findings demonstrate
method on synthetic data.

## Project structure

```
app/            FastAPI service + static web UI
src/
  build_dataset.py   dataset build (Session-1 loader + synthetic extensions)
  load_and_profile.py  original Session-1 loader (source of truth for customers)
  schema.py          tables, metric/dimension registries, allowlists
  retriever.py       TF-IDF + phrase-bonus RAG over metrics/
  sqlgen.py          semantic-layer SQL planner
  llm_client.py      optional OpenAI-compatible backend
  guardrails.py      SQL validation + read-only execution
  answer.py          grounded answer composition
  assistant.py       orchestration
metrics/        10 metric-definition docs (the RAG corpus)
evals/          eval_set.json, run_evals.py, results.md, ground_truth_v1.md
tests/          25 unit tests (guardrails, sqlgen, retriever)
data/           schema_notes.md (DB + CSV generated, gitignored)
```

## Roadmap

- LLM-mode eval run with a pinned model, reported alongside semantic mode
- Embedding-based retrieval comparison against TF-IDF on the same eval set
- Multi-turn follow-ups ("now break that down by contract")
- Snowflake backend behind the same guardrail layer
