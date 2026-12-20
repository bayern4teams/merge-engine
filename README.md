# merge-engine

Merge data from multiple heterogeneous databases (PostgreSQL, ClickHouse,
MongoDB) into one destination. An LLM does the schema understanding and the
ambiguous judgment calls; a human approves at review gates before anything is
written. Built to survive real third-party data — verified live against
Pagila (PostgreSQL), a 43-million-row ClickHouse table, and MongoDB's
`sample_mflix`.

- Users and managers: this file.
- Integrators and operators: [ARCHITECTURE.md](ARCHITECTURE.md).
- Developers: [TECHNICAL_IMPLEMENTATION.md](TECHNICAL_IMPLEMENTATION.md).
- Terms: [GLOSSARY.md](GLOSSARY.md) · What failed before:
  [docs/LESSONS.md](docs/LESSONS.md) · Step-by-step setup:
  [docs/User_Guide.md](docs/User_Guide.md)

<!-- verified: b11913f -->

## What it does

1. You point it at 1+ origin databases and exactly 1 destination.
2. You describe the merge in plain English ("merge customers from both DBs",
   or "merge everything about Nova").
3. The LLM parses the request, proposes which tables hold which entity, and
   proposes the field mapping to the destination schema.
4. merge-engine extracts, deduplicates ("is this row in DB A the same
   real-world entity as that row in DB B?"), and unifies the data.
5. You approve at review gates — table/entity dependencies, field mapping,
   scope (when scoped), match decisions, and always a final approval —
   before any write. Rejecting anywhere writes nothing.
6. The result lands in the destination with a reconciliation report (rows
   in / rows out / conflicts resolved / what was dropped or flagged). LLM
   token cost is accounted per run in the cost ledger and read from its own
   endpoint (`/api/workflow/{thread_id}/cost`, `src/llm/cost.py::CostLedger`).

```mermaid
flowchart LR
    A[origin databases<br/>PostgreSQL · ClickHouse · MongoDB] --> M[merge-engine]
    R[plain-English merge request] --> M
    M <--> L[LLM provider]
    M --> D[one destination<br/>unified + deduplicated rows]
    M --> H[you, at the review gates]
    H --> M
```

Caption: what goes in, what comes out, and where the human sits.

<!-- verified: b11913f -->

## Status

Implemented and live-verified: phases 0 through P, the Part-1 programme
(P1–P21, each with paired acceptance + attack tests under `tests/part1/`),
and the bench fix round F1–F10. As of 2026-12-20: 4,051 tests collected and
CI (13-stage `check.py all`, docs, rule checks) is green on the current
branch (`b11913f`). In flight: a queued fixer wave — 54 evidence-backed items
(FIX-1…FIX-55) in `.handoff/FIX_MASTER_LEDGER.md` (statuses OPEN/VERIFY/DESIGN),
gated on owner decisions per `.handoff/FIX_ROUND.md`; F11 exists only as a
memo, no code.
The per-suite quality state is the scorecard in
[docs/BENCH_SCORECARD.md](docs/BENCH_SCORECARD.md); the exit baseline every
later change is measured against is
[docs/verification/BASELINE_V1.md](docs/verification/BASELINE_V1.md).

| Result (measured) | Value | Evidence |
|---|---|---|
| Matcher on the labelled eval harness | precision 1.0000, recall 0.9950, 0.2% of pairs to human review | docs/verification/BASELINE_V1.md §2 |
| Ground-truth bench, 21 suites, final owner-gate pass (2026-12-10/11) | 12 green / 9 red; every red stopped at the load gate with nothing written. Best suites: febrl pairwise P/R/F1 0.991/0.998/0.995, `dblp_acm` 0.921/0.957/0.938 | docs/BENCH_SCORECARD.md (final owner-gate table) |
| Pre-load guardrails on real data | a real operator run blocked at 13.5% largest-cluster share against the operator's 1.57% ceiling — nothing written | commit 7d297d7, `.handoff/DECISION_whole_database_er_mode.md` §26 |
| Extraction scale proof | 43,276,150-row ClickHouse table in 44.6 min, 16,184 rows/s, 380.8 MB peak RSS, verified row-for-row | git blob `2a48845:TODO.md` §N.5 (living TODO.md since rewritten) |
| Speed after Part 1.5 | one full Boeing run 50.7 → 23.4 min; `resolve_entities` 2.44× faster | docs/verification/BASELINE_V1.md |
| Idempotent re-run | same input data → same cluster ids → destination updated, not duplicated | `src/mcp_server/tools/resolve_entities.py::_build_clusters` |
| Targeted merge | scoped "Nova" run added exactly its 10 rows to 732 → 742 companies, zero non-Nova rows | live-run record, commit 2a48845 (TODO.md Phase P evidence) |

Open quality gap, stated honestly: the weak axis the bench proved is
cross-source matching on the multi-source enterprise suites and
mega-cluster prevention — the gleif pair predicted zero cross-source
matches on the first pass (0/5052, 0/5102) and reached only xw F1
0.528/0.627 on the final pass, while pair suites like febrl reach 0.989;
9 of 21 suites were load-gate aborts. Resolution at 43M-row scale is still
unmeasured (20k records in 39 s is the best so far), and the eval fixture is
still lost to a `.gitignore` rule — see [docs/LESSONS.md](docs/LESSONS.md),
[docs/BENCH_SCORECARD.md](docs/BENCH_SCORECARD.md) and
`docs/architecture/known_problems.md` §19.1.

<!-- verified: b11913f -->

## Quickstart

```bash
python scripts/bootstrap.py        # venv, deps, frontend, hooks, graphs
```

Fill `LLM_API_KEY` in the generated `.env`, then:

```bash
.venv/bin/python -m src.main --mode gradio --port 7860    # Linux/macOS
```

(`--mode gradio` is the legacy flag name — it serves FastAPI + the React
SPA; `--mode both` is broken.) Or with Docker:

```bash
docker build -t merge-engine .
docker run -p 7860:7860 -e LLM_API_KEY=*** merge-engine
```

Open `http://localhost:7860`, enter origins and one destination on the
Setup screen, type a merge request, and approve through the gates. Full
setup, including Docker Compose files and standing up demo databases, is in
[docs/User_Guide.md](docs/User_Guide.md).

<!-- verified: b11913f -->

## One worked example

Merging the Pagila `staff` tables from two origins: both origins' rows enter
token blocking; a Fellegi–Sunter model (learned unsupervised from the run's
own data) scores each candidate pair; "MIKE Hillyer" and "Mike Hillyer" score
above the 0.95 auto-match bar and unify into one record, while two staff
sharing a first name but differing on email cannot share a cluster (conflict
repair). Pairs scoring between 0.70 and 0.95 wait at the matches gate for
your keep/split decision. The unified records map to the destination through
a mapping you approved earlier; `load_data` writes in one transaction and
the run report shows rows in, rows out, conflicts, and flagged drops. The
pipeline behind this is:

```mermaid
flowchart LR
    M[map fields<br/>map/skip only] --> E[extract → spool]
    E --> R[resolve<br/>blocking + scoring + clustering]
    R --> U[unify<br/>survivorship]
    U --> A[final approval<br/>pre-load invariants]
    A --> L[load<br/>one transaction]
```

Caption: the stages between your request and destination rows; the field
mapping and its gate run before extraction.

<!-- verified: b11913f -->

## Limits (measured, not smoothed)

- Exactly one destination per run; MongoDB is origin-only.
- ClickHouse destination loads are not transactional (PostgreSQL is).
- The web API has no authentication — localhost or trusted networks only.
- Single-process app: run tracking is in memory, so no `--workers 2`.
- Resolution at tens of millions of rows is unmeasured (see Status).
- A `completed` run status is not evidence of good results; score runs
  against ground truth independently (docs/LESSONS.md).

The full honest list, with severity: `docs/architecture/known_problems.md`.

<!-- verified: b11913f -->

## License

No license file exists in this repository yet and none is declared in
`pyproject.toml`. The code is therefore **not licensed for redistribution**;
the owner is deciding (flagged 2026-11-26 in the docs pass — see
[docs/LESSONS.md](docs/LESSONS.md) footer note). Until a `LICENSE` file
lands, treat all rights as reserved.

<!-- verified: b11913f -->

## Working on this repo

- Understand code through the graph tiers before reading source: graphify →
  graft → codebase-memory-mcp → raw files (`AGENTS.md` §"Code lookup
  order"). `python scripts/bootstrap.py` builds all three; a post-commit
  hook refreshes them (~8 s, no LLM).
- One verification command: `python scripts/check.py all` — exactly what CI
  runs. Run it before pushing.
- Agent rules (branch discipline, mechanical guards, ponytail):
  [AGENTS.md](AGENTS.md). Document map: [docs/INDEX.md](docs/INDEX.md).
- Observability: self-hosted Langfuse (`docker/langfuse-compose.yml`); one
  merge run = one trace, verifiable with
  `python -m scripts.diagnostics.verify_langfuse_trace <thread_id>`.

<!-- verified: b11913f -->
