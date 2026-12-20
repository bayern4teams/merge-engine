# Technical implementation

For developers of this project: where the code lives, how modules depend on
and talk to each other, the algorithms, and how to change it safely. System
view: [ARCHITECTURE.md](ARCHITECTURE.md). Terms: [GLOSSARY.md](GLOSSARY.md).
The per-subsystem reasoning walkthrough stays in
`docs/architecture/` (J2 — this file owns the developer map, not the prose).

## Where the code lives

```mermaid
flowchart TD
    subgraph ui[src/ui]
        FE[React SPA — frontend/src, built to dist/]
    end
    subgraph api[src/api]
        MAIN[main.py — /api routes]
        ERR[er_routes.py — /v1 ER surface]
    end
    subgraph orch[src/orchestrator]
        GRAPH[graph.py — StateGraph, MergeState, routers]
        NODES[nodes/ — one file per node]
        WM[workflow_manager.py — threads, resume]
        SPOOL[spool.py — RunSpool]
        ERS[er_service.py + er_hooks.py]
        PROF[profiles.py, decision_memory.py]
    end
    subgraph tools[src/mcp_server/tools]
        RES[resolve_entities.py, fellegi_sunter.py]
        MAP[map_fields.py, unify_entity_group.py]
        EXTRACT[extract_data.py, plan_scope.py]
        SPLINK[splink_*.py — optional extra]
    end
    subgraph conn[src/mcp_server/connectors]
        PGC[postgres.py, clickhouse.py, mongodb.py]
        DEST[postgresql_destination.py, clickhouse_destination.py]
        KS[keyset.py, watermark.py]
    end
    subgraph llmsrc[src/llm]
        CLI2[client.py, prompts/, cost.py, tracing.py]
    end
    UTILS[src/utils — config_loader, value_coercion, logging]
    FE --> MAIN
    MAIN --> WM
    ERR --> ERS
    WM --> GRAPH
    GRAPH --> NODES
    NODES --> tools
    ERS --> tools
    tools --> conn
    conn --> UTILS
    NODES -.-> CLI2
    tools -.-> CLI2
    CLI2 --> UTILS
```

Layers are machine-enforced, not convention: `src/api` →
`src/orchestrator` → `src/mcp_server/tools` → `src/mcp_server/connectors` →
`src/utils`, no reverse import; `src/llm` may be imported from below `api`
but must not import upward (`scripts/lint_arch.py`).

<!-- verified: b11913f -->

## Module map

| Area | Files | Owns |
|---|---|---|
| Entry / CLI | `src/main.py::main` | uvicorn boot, `--mode` flag (gradio name is legacy and the default since 2026-12-20; serves FastAPI + SPA) |
| HTTP | `src/api/main.py`, `src/api/er_routes.py::build_er_router` | `/api/*` dashboard routes, `/v1/*` ER contract |
| Workflow host | `src/orchestrator/workflow_manager.py::WorkflowManager` | start/resume/abort, status, gate payloads, profile capture |
| Graph | `src/orchestrator/graph.py::_build_builder`, `MergeState`, `HITL_NODES`, `NODE_SUCCESSOR` | nodes, edges, routers, `NETWORK_RETRY`, checkpointed compile |
| Nodes | `src/orchestrator/nodes/*.py` | thin async adapters: read state → call tool → return update |
| Extraction | `src/orchestrator/nodes/extract_data.py`, `tools/extract_data.py::extract_data_impl`, `connectors/keyset.py`, `connectors/watermark.py` | batched keyset reads into the spool, incremental watermarks, subject-scoped row filtering with family closure along the subject's verified self-links (F6b) |
| Entity resolution | `tools/resolve_entities.py::resolve_entities_impl`, `tools/fellegi_sunter.py::MatchModel` | blocking, scoring, band, clustering; blank values are missing data and contribute no evidence (F10) |
| Unification | `tools/unify_entity_group.py::unify_entity_group_impl`, `resolve_policy` | per-cluster merge, survivorship chain |
| Field mapping | `tools/map_fields.py::map_fields_impl` | heuristic-first mapping, LLM fallback, map/skip gate |
| Scope planning | `tools/plan_scope.py::plan_scope_impl`, `::_self_links_for` | "merge everything about X": per-entity link paths; the subject seed closes over the table's verified self-FK family (F6b) |
| Loading | `src/orchestrator/nodes/load_data.py::pre_load_gate`, `build_reconciliation_report`; `connectors/postgresql_destination.py` | pre-load invariants (ceiling proposals from the run's own movers, F8; identity picker on the densest naming column, F9), transactional write, `merge_engine.*` tables |
| ER service | `src/orchestrator/er_service.py`, `er_hooks.py` | online `/v1` paths, batch↔online hooks |
| LLM | `src/llm/client.py::LLMClient`, `prompts/`, `cost.py::SemanticCache`, `CostLedger` | one client class; every call passes cache + ledger |
| Profiles | `src/orchestrator/profiles.py::PINNED_KEYS` | pin the 4 non-deterministic LLM decisions |
| UI | `src/ui/frontend/src/` | React + Vite + TS SPA, served from `dist/` |

Node bodies are deliberately thin — the logic lives in `tools/` so it is
unit-testable without building a graph (`docs/architecture/overview.md` §0).

<!-- verified: b11913f -->

## The graph: 19 nodes, 6 interrupt points

The seven nodes that can record a `failure` are wired through
`_fallible_router` (a recorded failure goes to the error gate, not onward);
`map_fields` and `resolve_entities` route their own errors inside
`_map_fields_router` / `_resolve_entities_router`, and `plan_scope` never
raises so it carries none. HITL gates route through `_gate_router` (forward /
retry-the-producer / abort). Three review edges are conditional: the matches
gate fires only when `has_low_confidence_clusters`, the mapping gate only when
`has_unmapped_fields`, the scope gate only when a scope plan needs
confirmation; the deps gate and final approval always fire
(`src/orchestrator/graph.py::_scope_router`). `MAX_GATE_RETRIES = 3` caps both
retry layers (`src/orchestrator/graph.py`). The plain forward hops are pinned
in `NODE_SUCCESSOR`, the gate forwards in the routers — together they fix the
order: field mapping and its gate run before scope planning and extraction,
because `map_fields` works on schemas, not extracted rows.

Status life cycle of a run (`src/orchestrator/workflow_manager.py`):

```mermaid
stateDiagram-v2
    [*] --> running: start_workflow
    running --> interrupted: HITL gate reached (checkpointed)
    interrupted --> running: resume_workflow (approve/edit/retry)
    interrupted --> rejected: reject at any gate
    interrupted --> aborted: explicit abort (UI)
    running --> rejected: stream ends with load rejected
    running --> failed: unhandled failure, or load that failed to land
    running --> completed: stream ends, load approved
    failed --> running: retry via error gate
    rejected --> [*]
    aborted --> [*]
    completed --> [*]
```

`completed` means the stream ended — it is explicitly *not* proof of good
results; scoring runs are independent (docs/LESSONS.md, AGENTS.md §"Live
verification"). A run that loaded nothing never reports `completed`
(`_finalize_stream_status` refuses it).

<!-- verified: b11913f -->

## Workflow: entity resolution (the highest-consequence one)

```mermaid
flowchart TD
    A[records from spool] --> B[token blocking<br/>every word token = block key]
    B --> C[block filtering + purging<br/>IDF-based, measured geometric mean]
    C --> D[WNP meta-blocking<br/>edge weight vs endpoint mean]
    D --> E{surviving pairs > 5M?}
    E -->|yes| X[raise CandidatePairBudgetExceeded<br/>run fails loudly]
    E -->|no| F[Fellegi-Sunter scoring<br/>EM-fitted m; u from random unblocked sample]
    F --> G{score band}
    G -->|>= 0.95 auto-match| H[confident edges]
    G -->|0.70-0.95 band| I[pending_merge_candidates -> matches gate]
    G -->|< 0.70| J[excluded]
    H --> K[cluster: WNP prune -> conflict repair -> triangle support]
    K --> L[cluster ids<br/>reuse entity-map id, else deterministic_uuid]
    I -->|human pair/band decisions| M[rebuild_band_clusters]
    M --> L
```

Key invariants (why each exists is in
`docs/architecture/data_pipeline.md` §7):

- No comparison budget: a pair is excluded only because a block property
  says so; the 5M cap is an out-of-memory guard, `uncompared_pairs` is
  always 0 (`src/mcp_server/tools/resolve_entities.py::_generate_candidate_pairs`).
- `u` comes from 3,000 random *unblocked* pairs, never from the EM's blocked
  candidates (`tools/resolve_entities.py::_fit_match_model`, P13).
- Borderline pairs are never auto-unioned — over-merging is the worse error.
- Conflict repair: records disagreeing on an exclusive identifier (measured
  from the run's own corpus, P6) cannot share a cluster.
- Blank values are missing data: an empty string/NULL never counts as an
  agreement, and a shared domain with distinct paths is not identity
  (`src/mcp_server/tools/resolve_entities.py`, F10 — the fix that closed the
  null-key mega-cluster).

<!-- verified: b11913f -->

## Workflow: mapping, extraction, loading

1. `map_fields` runs right after the deps gate (on schemas, before any row
   moves): heuristics first, LLM only for the rest, and only `map` or `skip` —
   an LLM-proposed `new_column` is refused on the spot because the destination
   schema is authoritative (`src/mcp_server/tools/map_fields.py`, the
   `new_column` refusal); the only legitimate schema growth is
   `pending_schema_changes` reconciled at load
   (`src/orchestrator/nodes/load_data.py::_apply_schema_changes`). A pinned
   profile mapping is reconciled against the live destination schema on every
   run (`docs/architecture/data_pipeline.md` §9). Unmapped fields open the
   mapping gate.
2. `extract_data` pages each table by keyset (`>=` boundary +
   `boundary_seen` drop + md5/cityHash tiebreak) into the DuckDB spool,
   filtered to the scope plan's subject families when one exists; watermarks
   make the next run incremental (`connectors/keyset.py`).
3. `human_final_approval` shows `pre_load_gate` invariants (mapping-coverage
   floor; identity-NULL share, largest-cluster share, flagged-cluster count
   ceilings) with thresholds proposed from the run's own movers, never from a
   pinned all-zero population (F8,
   `src/orchestrator/nodes/load_data.py`); the operator's confirmed numbers
   are enforced at load (`pre_load_thresholds`).
4. `load_data` writes in one transaction (PostgreSQL stage-then-swap),
   refuses without `load_approval`, records the entity map, merge audit,
   watermarks, `er_redirect`/`er_entity_version`/`er_field_history` side
   effects in the same transaction, and builds the reconciliation report
   (`src/mcp_server/tools/load_data.py::load_data_impl`,
   `src/orchestrator/er_hooks.py::write_load_side_effects`).

<!-- verified: b11913f -->

## Key types

| Type | Where | Contract that matters |
|---|---|---|
| `MergeState` (TypedDict) | `src/orchestrator/graph.py` | reducer semantics: `operator.or_` dicts accumulate per entity; `failure` and `pending_schema_changes` are replace-semantics on purpose (`docs/architecture/state_and_graph.md` §2) |
| `MatchModel` / `FieldModel` | `src/mcp_server/tools/fellegi_sunter.py` | score = summed log2 evidence; `explain()` returns per-field bits |
| `RunSpool` | `src/orchestrator/spool.py` | per-run DuckDB table per entity; seq contiguity is a checked invariant |
| `MergeEngineError` + 4 subclasses | `src/orchestrator/utils/retry.py` | disposition `retry`/`fail`/`escalate`; unknown defaults to Permanent |
| `ErError` | `src/orchestrator/er_service.py` | maps to contract HTTP codes; 503 LOAD_RUNNING during a batch load |
| `RetryPolicy` (`NETWORK_RETRY`) | `src/orchestrator/graph.py` | attached per node at build time; HITL gates and pure-compute nodes carry none |

<!-- verified: b11913f -->

## Prompt layer

Eight stages, each a `.system.txt`/`.human.txt` pair under `src/llm/prompts/`
(request parsing, dependency analysis, entity→table selection, schema
matching, semantic type inference, borderline-pair adjudication, field
mapping, scope planning).
Loaded once at import into `PROMPT_TEMPLATES`; substitution is literal
`str.replace`, never `.format()` — prompts contain literal JSON braces and a
lost placeholder fails silently (enforced by the `no-str-format-on-prompts`
hook, `src/llm/__init__.py`). Every LLM request goes through one
`LLMClient` class; cache + ledger hook inside `.call()` so no call site can
bypass them. A missing prompt file returns `""` (fail-open) — a known
problem, §19.5 of `docs/architecture/known_problems.md`.

<!-- verified: b11913f -->

## Configuration

| Source | Holds | Loaded by |
|---|---|---|
| `config/config.yaml` | LLM provider/model/fallbacks, retry bounds, batch sizes, feature flags (`entity_resolution_enabled`, `field_mapping_enabled`), splink/matching defaults — `${ENV_VAR}` placeholders, no credentials | `src/utils/config_loader.py::load_config` |
| `.env` | `LLM_API_KEY`, `LANGFUSE_*` | python-dotenv at config-loader import |
| UI at runtime | all origin/destination connections | cached in `config/recent_connections.json` (plaintext passwords — known problem §18.3) |
| `config/profiles/*.json` | the 4 pinned decisions | `src/orchestrator/profiles.py::load_profile` |
| `MERGE_ENGINE_DECISION_MEMORY` (env) | decision-memory file path (fallback when the state key is absent) | `src/orchestrator/nodes/resolve_entities.py` reads it for `src/orchestrator/decision_memory.py` |

The LLM client timeouts and retries live in `config/config.yaml` (`timeout:
180`, `max_retries: 4` — raised for shared inference-host congestion, an
incident dated 2026-12-17 in the config comment, commit 217169e landed
2026-12-19; embedding calls keep `timeout: 30`). Note the
caveat recorded in `.handoff/REALUSER_issue6_timeout_config_dead_key.md`: not
every call site forwards these fields yet (fixer ledger item).

<!-- verified: b11913f -->

## Tests, checks, CI

| Command | What it proves |
|---|---|
| `python scripts/check.py all` | the 13-stage gate CI runs: lint, format, arch, docs, portability, layout, guards, deps, types, frontend, test, eval, prompts |
| `pytest` | 4,051 tests collected (live count, branch `feat/part1-fixes`, 2026-12-20); strict mode since 2026-12-20: `xfail_strict` + `--strict-markers --strict-config` (unknown marker, stray ini key or unexpected XPASS fails the run — L7) |
| `pytest tests/part1/` | the Part-1 programme's per-requirement suites: paired acceptance + attack tests (P1–P21, D-series, PRE-D) with live-repro harness — gated IN FULL by `check.py test` since 2026-12-20 (was: only the p21 acceptance file) |
| `python scripts/check.py deps` | M4: deptry (pinned dev extra) — no unused declared, no undeclared imports; blocking since 2026-12-20 |
| `python scripts/check_layout.py` | M1 root files on the owner-approved list; M2 no tracked file matches `.gitignore` |
| `scripts/ci_rule_checks.py {exception-lines,removed-tests,assert-tests} BASE HEAD` | C5/L1/L4 change-guards (same commands run in `rule-checks.yml`) |
| `python -m tests.eval.score` | matcher eval against the labelled harness (fixture gap — see ARCHITECTURE.md "Quality") |
| `scripts/lint_arch.py` | layering + no-module-level-mutable-state in `tools/`, ratcheted on `arch-lint-baseline.txt` (shrink-only) |
| `scripts/lint_docs.py` | every doc link and `path:line` citation under `docs/` still resolves |
| pre-commit guards via `check.py guards` | blanket-gitignore ban, `sample_databases/` ban, `.format()`-on-prompts ban, bare-`except-pass` ratchet, requirements/pyproject drift |

Rules that read like style are scar tissue: each guard in `.pre-commit-config.yaml`
maps to a measured past failure (`AGENTS.md` §"Rules that are mechanically
enforced"). Do not add a new destination column, ever; do not hand-edit
`arch-lint-baseline.txt` to hide a new violation.

<!-- verified: b11913f -->

## How to change this safely

- Understand through the graph tiers first (`AGENTS.md` §"Code lookup order"),
  then read the real lines (E1/E2).
- A new node: add it to `NODE_SUCCESSOR` too, or the error gate's "skip"
  silently downgrades to "abort" (`src/orchestrator/graph.py::NODE_SUCCESSOR`).
- Touching gate logic: read the HITL resume trap first — an
  `interrupt_before` gate's body never runs on resume; put resume-time work
  in `WorkflowManager.resume_workflow`/shared helpers (`apply_band_decisions`
  is shared for exactly this reason).
- A bug fix starts with a test that fails before and passes after (D3);
  expected values never come from running the code under test (L2).
- Decide which of the four main docs a change affects and update it in the
  same commit, naming the decision "Docs: …" (J13, checked by
  `scripts/ci_rule_checks.py`).
- Release/CI: GitHub Actions (`ci.yml` = `check.py all`; `docs.yml`,
  `docker.yml`, `bootstrap.yml`, `audit.yml`, `rule-checks.yml` by paths);
  run them locally before pushing (G3).

<!-- verified: b11913f -->
