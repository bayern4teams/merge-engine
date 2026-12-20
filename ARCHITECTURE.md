# Architecture

How merge-engine fits together, runs, stores data, and what it guarantees.
Readers: DevOps, CTO, data scientists, DBAs, integration teams. The step-by-step
internal walkthrough stays in
[`docs/architecture/`](docs/architecture/overview.md); this file owns the
system view (J1, J2). Terms are from [GLOSSARY.md](GLOSSARY.md).

## What the system is

One pipeline: read many origins, decide which records are one real-world
entity, write unified records into exactly one destination. The LLM decides
schema and ambiguity; a human approves at HITL gates before any write. The
core is a LangGraph state machine; FastAPI and a React SPA drive it.

<!-- verified: b11913f -->

## System context

```mermaid
flowchart LR
    subgraph origins["Origins (read-only)"]
        PG[(PostgreSQL)]
        CH[(ClickHouse)]
        MO[(MongoDB)]
    end
    REQ[merge request<br/>plain English] --> APP
    APP[merge-engine<br/>FastAPI + LangGraph + React SPA]
    PG --> APP
    CH --> APP
    MO --> APP
    APP <--> LLM[LLM provider<br/>OpenAI-compatible + embeddings]
    APP -->|after final approval| DEST[(Destination<br/>PostgreSQL or ClickHouse)]
    APP -->|reconciliation report| REP[run reports<br/>logs/run_reports]
    APP -.traces.-> LF[Langfuse<br/>self-hosted]
```

Inputs: one or more origin databases and one destination (exactly one, by
design). Outputs: unified rows plus a reconciliation report. The only
external services are the LLM provider and optional self-hosted Langfuse
(`src/main.py::main`, `src/mcp_server/connectors/`).

<!-- verified: b11913f -->

## Deployment

Two compose files, both run the same image built by `Dockerfile`.

```mermaid
flowchart TB
    subgraph host[Docker host]
        subgraph appc[merge-engine container]
            APP[python -m src.main --mode gradio --port 7860<br/>FastAPI + React SPA + LangGraph]
        end
        subgraph lfc[Langfuse stack - docker/langfuse-compose.yml]
            LW[langfuse web :3003]
            LWO[langfuse-worker :3033]
            LCH[ClickHouse]
            LR[Redis]
            LM[MinIO :9090]
            LP[(PostgreSQL)]
        end
    end
    USER[operator browser] --> APP
    APP --> ORIGINS[origins + destination<br/>entered at runtime, not composed]
    APP -.LANGFUSE_HOST.-> LW
    LW --> LWO
    LWO --> LCH
    LWO --> LR
    LWO --> LM
    LWO --> LP
```

| Piece | File | Notes |
|---|---|---|
| App image | `Dockerfile` | multi-stage (Node 22 frontend build, Python 3.11 runtime), `EXPOSE 7860` |
| App run | `docker/app-compose.yml` | one service, `7860:7860`, env from `.env` |
| Tracing | `docker/langfuse-compose.yml` | ports 3003 (web), 3033 (worker), 9090 (MinIO) |
| Config sources | `config/config.yaml` (no credentials), `.env` (secrets), UI-entered connections, `config/profiles/*.json` | `src/utils/config_loader.py::load_config` |

Constraints that matter operationally: the app is single-process (run
tracking lives in memory — `src/orchestrator/workflow_manager.py::WorkflowManager`),
and the SQLite checkpointer (`data/checkpoints.db`) allows one writer.
`--mode both` is broken; `--mode gradio` serves FastAPI + the SPA
(`src/main.py::parse_args`).

<!-- verified: b11913f -->

## Main data flow

Row data never travels through graph state; only ids and decisions do.

```mermaid
flowchart LR
    O[origins] -->|keyset pagination| EX[extract_data]
    EX -->|rows| SP[("spool<br/>logs/spool/{run_id}.duckdb")]
    SP --> RE[resolve_entities<br/>blocking + Fellegi-Sunter + clustering]
    RE --> UN[unify_entities<br/>survivorship]
    MF[map_fields<br/>schema-level, map/skip only] -->|approved mapping| LO[load_data<br/>transactional]
    UN -->|after final approval| LO
    LO --> D[(destination)]
    LO --> RR[reconciliation report]
    RE -.borderline band.-> G1[matches gate]
    MF -.unmapped fields.-> G2[mapping gate]
```

Caption: row data moves extract → resolve → unify → load; `map_fields`
works on schemas and is approved before extraction (see the workflow
sequence below).

Why the spool exists: a 43-million-row list inside a checkpoint is not
something SQLite should serialize per node (`src/orchestrator/spool.py::RunSpool`,
`docs/architecture/data_pipeline.md` §5). Keyset pagination (with a hash
tiebreak) replaced OFFSET after OFFSET silently lost 33% of rows in a
measured test (`src/mcp_server/connectors/keyset.py`).

<!-- verified: b11913f -->

## Data contract (destination tables)

The system writes destination data tables plus its bookkeeping tables:
`merge_engine_*` in the configured destination schema (default `public`)
(`src/mcp_server/connectors/postgresql_destination.py::ensure_entity_map`,
`::ensure_extraction_state`, `::ensure_merge_audit`) and the ER-service
`er_*` tables in schema `merge_engine` (`::ensure_er_side_tables`).

```mermaid
erDiagram
    merge_engine_entity_map {
        text entity_type
        text record_id
        text cluster_id
    }
    merge_engine_merge_audit {
        text run_id
        text record_a
        text record_b
        double confidence
        jsonb evidence
    }
    merge_engine_extraction_state {
        text origin_id
        text table_name
        text watermark_kind
        text last_value
    }
    er_entity_version {
        text entity_type
        text id
        int version
    }
    er_redirect {
        text entity_type
        text old_id
        text new_id
    }
    er_idempotency {
        text key
        int status
        jsonb response
    }
    er_enrichment_record {
        text record_id
        text entity_type
        jsonb attributes
    }
    er_model {
        text entity_type
        jsonb params
    }
    er_review {
        text ticket
        text status
    }
    er_type_registry {
        text entity_type
        jsonb fields
        text identity_fields
    }
    er_field_history {
        bigint event_id
        text id
        text field
        jsonb old
        jsonb new
    }
    er_split {
        text entity_type
        text id
        text new_id
    }
    er_extension_outbox {
        text entity_type
        text id
        jsonb payload
        text state
    }
    merge_engine_entity_map ||--o{ er_redirect : "merged ids redirect"
    merge_engine_entity_map ||--o| er_entity_version : "versioned per id"
    er_entity_version ||--o{ er_field_history : "field events"
```

Hard rules of the contract: the destination schema is fixed — field mapping
is `map`/`skip` only, a new destination column is refused in code
(`src/mcp_server/tools/map_fields.py::map_fields_impl`); unmapped fields go to
`unmapped_fields`, never invented into columns. Cluster ids reuse a member's
previously assigned id when the entity map has one, else derive
deterministically (`_assign_cluster_id` → `deterministic_uuid`), so re-running
unchanged data updates rows instead of duplicating them. The online contract for integrators is the `/v1`
ER service: `MATCHED` / `CREATED` / `AMBIGUOUS` decisions and `503 + Retry-After`
during a batch load (docs/er_contract_v13.md, `src/api/er_routes.py::build_er_router`).

<!-- verified: b11913f -->

## Main workflow (with gates)

```mermaid
sequenceDiagram
    actor OP as Operator
    participant UI as React SPA
    participant API as FastAPI
    participant WM as WorkflowManager
    participant G as LangGraph graph
    participant DB as Destination
    OP->>UI: merge request + connections
    UI->>API: POST /api/workflow/start
    API->>WM: start_workflow
    WM->>G: stream (checkpointed per node)
    Note over G: preflight → discover_schemas →<br/>parse_request → analyze_dependencies
    G-->>OP: deps gate (interrupt)
    OP->>UI: approve/edit/retry/reject
    UI->>API: POST /api/workflow/{id}/feedback
    API->>WM: resume_workflow
    WM->>G: resume
    Note over G: map_fields → [mapping gate] → plan_scope<br/>→ [scope gate] → extract → resolve → [matches gate] → unify
    G-->>OP: final approval (pre-load invariants)
    OP->>UI: confirm thresholds + approve
    UI->>WM: resume
    G->>DB: load_data (transactional, refuses without approval)
    G-->>WM: reconciliation report
    WM-->>UI: status completed
```

The graph pauses via `interrupt_before` (`src/orchestrator/graph.py::HITL_NODES`);
the SQLite checkpoint is what makes a gate survive an app restart. A clean run
skips the matches and mapping gates (nothing to review); the deps gate and the
final approval always fire (`src/orchestrator/graph.py::_build_builder`).

<!-- verified: b11913f -->

## Guarantees — and what it never does

| Guarantee | Mechanism |
|---|---|
| No write without explicit final approval | `load_data` refuses unless `load_approval is True`, checked independently of routing (`src/orchestrator/nodes/load_data.py`) |
| Reject anywhere writes nothing | every gate's `abort` route ends the run (`src/orchestrator/graph.py::_gate_router`) |
| Re-run of unchanged data does not duplicate | deterministic cluster ids + entity map + watermarks |
| No invented destination columns | map/skip-only mapping gate (`src/mcp_server/tools/map_fields.py::map_fields_impl`) |
| PostgreSQL loads are all-or-nothing | stage-then-swap in one transaction (`src/mcp_server/connectors/postgresql_destination.py`) |
| A pair is never dropped because a counter ran out | no comparison budget; the 5M pair limit is an out-of-memory guard that fails the run loudly (`src/mcp_server/tools/resolve_entities.py::_MAX_CANDIDATE_PAIRS`) |
| A failed node stops the run, or a human decides | error taxonomy + error gate (`src/orchestrator/utils/retry.py::classify_exception`) |
| A statistically suspicious bulk never reaches the destination | pre-load invariants refuse the load before anything is written; measured twice: a real-user run blocked at 13.5% largest-cluster share against the operator's 1.57% ceiling, nothing written (7d297d7, `.handoff/DECISION_whole_database_er_mode.md` §26), and all 9 red suites of the final bench pass stopped at the load gate with `nothing written` (docs/BENCH_SCORECARD.md, final owner-gate table) |

Not guaranteed, stated honestly: ClickHouse destination loads are not atomic;
a `completed` status is not proof of good results (runs are scored
independently — see docs/LESSONS.md); over-merging is biased against, so
borderline pairs go to a human, never to an auto-merge.

<!-- verified: b11913f -->

## Quality and performance, as measured

| Claim | Value | Source |
|---|---|---|
| Matcher on the eval harness | precision 1.0000, recall 0.9950 (Fellegi–Sunter + term frequency), 0.2% of pairs to review | docs/verification/BASELINE_V1.md §2 |
| Extraction at scale | 43,276,150-row ClickHouse table: 44.6 min, 16,184 rows/s, 380.8 MB peak RSS, verified row-for-row | git blob `2a48845:TODO.md` §N.5 (the living TODO.md was since rewritten; row count also in docs/architecture/data_pipeline.md §6) |
| One full Boeing run | 50.7 min → 23.4 min; `resolve_entities` 2.44× | docs/verification/BASELINE_V1.md |
| Blocking pruning loss (WNP) | 4–19% of true pairs vs uncapped, measured | docs/architecture/known_problems.md §18.4 |
| Ground-truth bench, 21 suites, final owner-gate pass (2026-12-10/11, single tip 657117b) | 12 green / 9 red; every red stopped at the load gate with nothing written | docs/BENCH_SCORECARD.md (final owner-gate table) |
| Best suites on that pass | febrl pairwise P/R/F1 0.991/0.998/0.995; `dblp_acm` 0.921/0.957/0.938 | docs/BENCH_SCORECARD.md (final owner-gate table) |
| Cross-source matching | the measured weak axis on the multi-source enterprise suites: the gleif pair predicted zero cross-source matches on the first pass (xw 0/5052, 0/5102, 2026-11-29); the final pass reaches xw F1 0.528 (`gleif_norway`) / 0.627 (`gleif_sirene`), while a pair suite like febrl reaches 0.989 | docs/BENCH_SCORECARD.md (s2 rows + final owner-gate table) |
| Resolution at 43M rows | **unknown — never measured**; 20k records in 39 s is the best measured so far | docs/architecture/known_problems.md §19.1 |

The eval fixture (1,500 rows) was lost to a blanket `.gitignore` rule and is
still being regenerated (`tests/eval/pagila_staff.csv` absent as of 2026-12-20);
until it returns the harness runs on a stub with a block-share guard, and the
BASELINE_V1 numbers date from the full fixture (skip-guard in
`tests/eval/score.py`).

<!-- verified: b11913f -->

## Security and personal data

- The API has no authentication. Bind it to localhost or a trusted network
  only (docs/architecture/known_problems.md §19.8).
- Connection passwords are stored plaintext in `config/recent_connections.json`
  (gitignored); run profiles strip secrets deliberately
  (`src/orchestrator/profiles.py`).
- Credentials live in `.env`; `config/config.yaml` carries `${ENV_VAR}`
  placeholders only (`src/utils/config_loader.py::load_config`).
- The ER service answers `503` during a batch load rather than racing the
  merge (`src/orchestrator/er_service.py::acquire_write_locks`); idempotency
  keys are retained ≥ 30 days
  (`src/mcp_server/connectors/postgresql_destination.py::purge_er_idempotency`).
- Data stays between the configured databases and the configured LLM
  provider; prompt payloads contain record values by design (borderline-pair
  adjudication) — treat the LLM endpoint as in-scope for confidentiality
  (`src/llm/prompts/entity_resolution.human.txt`).

<!-- verified: b11913f -->

## API surface for other projects

| Surface | Purpose | Code |
|---|---|---|
| `/api/workflow/*` | start, status, cost, matches, timeline, feedback, abort | `src/api/main.py` |
| `/v1/*` (ER service) | online entity resolution for the Enrichment Engine: `entities:resolve`, `entities:search`, `PATCH /entities/...`, `/history` | `src/api/er_routes.py::build_er_router` |
| `/api/splink/*` | second matcher engine: recommend, train, predict, model versioning | `src/api/main.py`, docs/decisions/0004-adopt-splink-matcher.md |

Full route list and shapes live in `docs/architecture/orchestration_and_ui.md`.

<!-- verified: b11913f -->

## Libraries and standards

| Library | Role | Decision record |
|---|---|---|
| LangGraph (+ SQLite checkpointer) | workflow, HITL interrupts, retry policy | — |
| Splink (optional extra, `>=4,<5`) | second probabilistic matcher, A/B-gated | docs/decisions/0004-adopt-splink-matcher.md |
| DuckDB | per-run spool, in-process | — |
| networkx + sqlglot | join/lineage graphs | docs/decisions/0009-adopt-networkx-sqlglot-jailer-model.md |
| Valentine | first-pass schema matching | docs/decisions/0005-adopt-valentine-schema-matching.md |
| Great Expectations (optional `dq` extra) | format checks, isolated | docs/decisions/0008-adopt-great-expectations-optional-format-checks.md |
| Langfuse (self-hosted) | traces: one run = one trace | `docker/langfuse-compose.yml` |

Rejected options (Neo4j, DataHub, OpenMetadata, HierGAT, Relater, semantica,
Informatica) are recorded as ADRs and as lessons in docs/LESSONS.md.
Desbordante (ADR 0006) and datasketch (ADR 0007) are adopted on paper but
not wired today: neither is a `pyproject.toml` extra nor imported anywhere
in `src/` — the networkx comment in `pyproject.toml` still calls them
"extras" (a code-side note, left for the code owner).

<!-- verified: b11913f -->

## Further detail

- Internal design and reasoning: `docs/architecture/overview.md` and siblings.
- How to change the code safely: [TECHNICAL_IMPLEMENTATION.md](TECHNICAL_IMPLEMENTATION.md).
- What was tried and did not work: [docs/LESSONS.md](docs/LESSONS.md).
- Design decisions: `docs/decisions/` (ADRs).

<!-- verified: b11913f -->
