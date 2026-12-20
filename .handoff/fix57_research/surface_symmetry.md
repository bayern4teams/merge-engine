# FIX-57 lane: UI / REST / MCP start-surface symmetry for 3-mode scope selector
Read-only audit at tip `03d25b7`. No files in the repo were touched. All file:line verified against on-disk bytes.

## 0. The three scope modes (owner requirement, context)
`.handoff/DECISION_whole_database_er_mode.md` is the binding decision record (D-1…D-7):
- **named** (Option A): ER scoped to a named company + closure of its related entities (today's company-name box).
- **full** (Option B): every entity in every category of the configured origins, all rows (§6: "all rows, all categories; relatedness is inherent").
- **tables** (new third mode): operator picks which source tables participate — today this only exists *post-parse* at the scope gate (per-row `enabled` toggles, `Feedback.scope_plan`, `src/api/main.py:285-289`), never at start.

Design constraint from the same doc (§8 fact 1, verified): **blank subject does NOT guarantee whole-DB** — with `pre_set_scope=None`, `parse_request.py:461-470` lets the LLM extract a subject from free text and silently scope the run. Any `full` mode needs a server-respected signal that suppresses LLM scope activation, not just a blank field.

## 1. The three entry surfaces TODAY

### 1a. REST — `POST /api/workflow/start` (`src/api/main.py`)
Model `WorkflowStart` (`src/api/main.py:218-248`):
- `request: str` (required non-blank, validated in handler `:631-632`)
- `subject: str | None = None` (`:226`) — subject-first shortcut; when set, `merge_scope` is derived directly from it (`graph.py:879-883`: `{active: True, subject, scope_type: "company"}`), skipping LLM extraction.
- `origins: list[dict]` (required, `:633-634`), `destination: dict` (required, `:635-636`) — **neither carries a table list** (`OriginConfig`/`DestinationConfig` have no `tables` field; `src/ui/frontend/src/api.ts:15-36`).
- `profile_name`, `save_as_profile`, `full_remerge`, `conflict_policy`, `matching_rules`, `run_config` (incl. `auto_approve_gates`, validated against `REVIEW_GATES`, `:637-644`; `REVIEW_GATES` def `src/orchestrator/graph.py:54-64`).
Handler forwards everything to `WorkflowManager.start_workflow` (`:662-673`; manager `src/orchestrator/workflow_manager.py:143-223` → `get_initial_state` `src/orchestrator/graph.py:824-890`).
**Scope expression on this wire today is binary: `subject` set ⇒ company-scoped; unset ⇒ LLM-decides (NOT guaranteed full).** There is no mode field, no tables field.

### 1b. MCP — `src/mcp_server/server.py`
**There is NO workflow-start MCP tool.** `list_tools` (`src/mcp_server/server.py:94-277`) exposes exactly 7 step-level primitives: `discover_schema` (:96), `extract_data` (:113), `resolve_entities` (:155), `unify_entity_group` (:179), `map_fields` (:200), `load_data` (:225), `extend_schema` (:252). None takes `request`/`subject`/`origins`; none starts a LangGraph run. `register_tool` (`:359`) has no callers repo-wide. The many modules in `src/mcp_server/tools/` are dual-purpose plain functions called directly by orchestrator nodes (docstring `src/mcp_server/tools/__init__.py:1-10`), not MCP-exposed.
⇒ **The MCP surface today cannot express ANY scope mode** — an MCP client can only drive the pipeline step-by-step, and even then `extract_data`'s `filter` arg (`server.py:145-149`) is the only scope-ish lever.

### 1c. UI — `PipelineScreen.tsx` + `api.ts`
- Default path: company-name box (`src/ui/frontend/src/components/PipelineScreen.tsx:59-65`, input `:296-302`); Start guard requires non-blank name (`:169-170`, `:285`, disabled-hint `:398-410`). On start it **synthesizes request text** `` `Merge all information about ${subject}.` `` and sends `subject` (`:181-184`).
- Advanced path (`<details>` at `:307-318`): free-text `request` only, sends `subject: undefined` (`:184`) — whole-DB then depends entirely on the LLM *not* extracting a subject (the Danger-2 hazard above).
- Wire shape: `startWorkflow(body)` in `src/ui/frontend/src/api.ts:210-233` mirrors `WorkflowStart` 1:1 — so **UI and REST are symmetric on fields today; the divergences are UI-only *semantics*** (name box = subject shortcut; full-DB = an unlabeled accident of the advanced path; table selection only possible later at the scope gate).
- Bench driver precedent: `.tmp/bench_tools/run_driver.py` sends no `subject` key at all (DECISION doc §7 fact 1).

### Divergence summary
| lever | REST | MCP | UI |
|---|---|---|---|
| named company scope | `subject` field | ✗ (no start tool) | name box (sends `subject`) |
| whole-DB | blank `subject` + hope LLM finds nothing | ✗ | only implicit via Advanced text |
| chosen tables | ✗ (only mid-run via `Feedback.scope_plan`) | ✗ | only mid-run (scope-gate checkboxes, `Gates.tsx:564-660`) |
| origins/destinations | full | step-level conn args only (`discover_schema` takes config `origin_id` only) | wizard forms |

## 2. Gates & reports that must reflect scope

Gate payload builders (all in `src/orchestrator/nodes/human_nodes.py`, shared with the status path — `workflow_manager.py:683-793` re-uses them because `interrupt_before` means the node body hasn't run):

1. **Dependency gate** `_build_deps_interrupt` (`:55-89`): `dependency_tree`, `entity_tables`, `origin_schemas`, `table_selection_notes`, `table_roles`, cycles. Scope-neutral content, but in **tables mode** the tree is built over the *whole* discovered schema; out-of-selection tables must be labeled "not in chosen scope", not dropped silently (same "never silent" law as FIX-30).
2. **Scope gate** `_build_scope_interrupt` (`:150-210`) + router `_scope_router` (`graph.py:282-293`: gate shows **only when `merge_scope.active` and a plan exists**): payload is subject-centric — `subject`, `subject_entity` (default "company"), `candidates`, plan rows with `enabled`. **This gate does not exist for full/tables runs today.** In the 3-mode world: `named` keeps it; `full` should show a confirmation surface ("Entire database: all N entity groups / M tables", DECISION §7 fact 5 mitigation); `tables` needs the gate repurposed to a table-selection confirmation (per-origin table rows with in/out-of-scope labels). UI render: `Gates.tsx:564-660` hard-codes the scoped-company copy ("This merge is scoped to **{subject}**") — mode-conditional copy required.
3. **Matches gate** `_build_matches_interrupt` (`:367+`): per-entity cluster stats. Scope consequence: in **named mode** `extract_data` skips entities with no subject ids (`extract_data.py:329-462`, scoped-skip notes) → fewer entities reach the gate; that must never read as "these categories don't exist". In **tables mode** entities whose tables were deselected are absent *by design*.
4. **Mapping gate** `_build_mapping_rows` (`:714+`), router fires only on unmapped fields (`graph.py:304-309`): withheld fields from out-of-scope tables must be classified, see §2.6.
5. **Final approval** `human_final_approval` (`:864-929`): payload = summary + `pending_schema_changes` + `destination_defects` (P17) + `pre_load_gate` (`src/orchestrator/nodes/load_data.py:752-930`).
6. **Pre-load invariants / withheld domains** — the big one:
   - `pre_load_gate` computes `mapping_coverage`, `null_identity_share`, `largest_cluster_share`, `flagged_clusters` (`load_data.py:386-390`) and the **withheld-domains truth table** `_withheld_truth_table` (`:613-686`) — reason classes `no_home | alias_miss | contract_refusal | other`, `fully_withheld` flag, `entities_fully_withheld` (`:918-922`). UI renders it as a RED headline "Data the loader will NOT write" (`Gates.tsx:803-890`, color law `:777`).
   - There is already a precedent pattern for scope-shaped exemptions: F3 out-of-contract coverage exemption — entities judged **out of** `mapping_coverage`, "named in the payload, never silent" (`load_data.py:540-560, 792-800`, payload key `coverage_exempt` `:898`), pinned by `tests/unit/test_f3_gate_contract_scope.py`.
   - **Issue #7 / G-13 / FIX-30 lesson (`.handoff/FIX_MASTER_LEDGER.md:96`, DECISION §14, §25):** withheld data rendered as a clean success caused real incidents; a fully-withheld entity must be flagged, never silent. In **tables mode** every deselected entity will look withheld. **Required change:** a distinct reason class / exemption label — e.g. `out_of_chosen_scope` in the withheld reason classes + a `scope_exempt` list parallel to `coverage_exempt` — so a tables-scoped run's final gate says "X entities out of chosen scope (by design)" and NOT "withheld: no_home/contract_refusal", and `would_fail` must not fire on by-design exclusions the way it fires on silent drops. Same for `mapping_coverage` denominator (measure only over in-scope entities).
   - G-13 (base-table view filter, FIX-23 / `tests/unit/test_fix_mapping_slice_2026_12.py:18`) is orthogonal but lands in the same payload (contract-side defects) — unchanged by scope.
7. **Extraction notes:** scope skips are already surfaced via `table_selection_notes` and per-entity skip logs (`extract_data.py:195-218, 438-462`) — tables mode should ride the same "never silent" channel.

## 3. Tests that will need new cases for 3 modes
Start validation / wire:
- `tests/unit/test_api.py` — `test_start_requires_request` (:91), `test_start_requires_origins` (:99), delegation/passthrough tests (`:107`, `:316`, `:330`, `:350`, `:367`), `test_feedback_passes_scope_plan` (:163). **New:** mode validation matrix (`named` w/o company ⇒ 422; `tables` w/o tables ⇒ 422; unknown mode ⇒ 422; `full` ignores/suppresses subject), mode passthrough into `start_workflow`.
- `tests/unit/test_subject_mode.py` (:17-65) — pins subject-first/blank/whitespace ⇒ `merge_scope` shapes. **New:** `get_initial_state` mode equivalents: `full` ⇒ explicit inactive + LLM-suppression marker; `tables` ⇒ tables whitelist in initial state; keep old tests green (blank subject stays inactive only for legacy/no-mode requests).
- `tests/integration/test_workflow_manager.py`, `test_graph_workflow.py`, `test_human_in_the_loop.py` — gate-resume flows; add full-mode (scope gate must NOT interrupt) and tables-mode (selection confirmation) paths.
Scope/plan behavior:
- `tests/unit/test_plan_scope.py` — router trio (:964-982) pins "gate only when active+plan"; `test_interrupt_payload_shape` (:984), enabled-default (:1068), gate resume (:1117-1126). Tables mode changes the router predicate and payload ⇒ all need mode-aware variants.
- `tests/unit/test_f6b_subject_family_closure.py`, `test_f6_scope_llm_fallback_loud.py`, `test_dest_family.py` — named-mode closure semantics (extract_data `_close_subject_family` :976) must stay pinned; add "tables mode does NOT closure-pull".
Gate payload shape:
- `tests/unit/test_gate_withheld_cardinality.py` (:85-147) — withheld-first ordering, reason classes, fully-withheld flag ⇒ add `out_of_chosen_scope` class + `scope_exempt` assertions.
- `tests/unit/test_f3_gate_contract_scope.py` (all 6) — the exemption machinery to mirror for scope exemptions.
- `tests/unit/test_final_approval_ack.py` (:72-140) — `would_fail` + typed ack (FIX-33/issue #11): must verify tables-mode by-design exclusions don't trip the ack gate spuriously and real violations still do.
- `tests/unit/test_phase_k_gates.py`, `test_mapping_gate.py`, `test_matches_gate_anomalies.py`, `test_p9/p17_gate_hook.py` — payload-shape pins.
- part1: naming tests live under `tests/part1/test_d*/test_p*` acceptance/attack files; none pins a start-mode contract yet — a `scope`-mode acceptance/attack pair would fit the house style.

## 4. Config/defaults interaction
- `config.yaml:78-87` `scope: {max_hops, join_graph_sample_size}` — only consulted by scoped planning (`plan_scope.py`, `test_plan_scope.py:203`); no-ops for `full`/`tables`; keep as named-mode-only.
- `config.yaml:117-143` `matching:` (bands `match_threshold 0.5` / `exclude_threshold 0.2`, trigram flag) + per-run `matching_rules` override keyed **per entity type** with `_default` (`main.py:241-246`; strictness clamp `src/mcp_server/tools/resolve_entities.py:322-336`). Interaction: in `named`/`tables` modes rules keyed to out-of-scope entities silently no-op — surface "N matching_rules entries never applied (entity out of scope)" as a note, or the operator believes tuning took effect. `strictness` itself is scope-independent.
- Profiles (`src/orchestrator/profiles.py`, `PINNED_KEYS` incl. `matching_rules` :67): a saved profile must record the mode + table list, else replay of a `tables` run silently re-widens scope.

## 5. Proposed identical wire contract (all three surfaces)
One object, same keys everywhere — **`merge_target`**:
```json
{ "mode": "named" | "full" | "tables",
  "company_name": "Airbus",          // required iff mode == "named"
  "tables": [ {"origin_id": "diffbot", "table": "companies"}, ... ]
                                       // required non-empty iff mode == "tables"
}
```
Mapping per surface:
1. **REST** (`WorkflowStart`): add `merge_target: MergeTarget | None`. Absent ⇒ today's legacy behavior (subject field if present, else LLM-extract) so every existing caller/test stays green. Present ⇒ authoritative: server validates the cross-field rules above (400/422 like `:631-644`) and `get_initial_state` sets `merge_scope` directly:
   - `named` → `{active: True, subject, scope_type: "company"}` (unchanged shape, `graph.py:879-883`).
   - `full` → `{active: False, subject: "", scope_type: "none", declared: "whole_database"}` **plus suppression of the LLM scope branch** at `parse_request.py:461-470` (pre-set-declared "full" must win exactly like pre_set_scope wins today — closes §8-fact-1 hazard; DECISION §8 fact 3 explicitly asks for a "scope declaration surfaced in run logs").
   - `tables` → `{active: True, scope_type: "selected_tables", tables: [...]}` — never company-subject, so `_scope_router` must gain a branch (mode-aware, not the current `active and has_plan` predicate alone). Whitelist applied after `discover_schemas` as a schemas filter BEFORE `parse_request` grouping — so `group_tables_into_entities` sees only chosen tables and the "orphan ⇒ ValueError" invariant (`parse_request.py:377`) stays intact; chosen tables must be validated against discovered schemas (unknown table ⇒ 422 at start, not a mid-run mystery).
   Keep `subject` one release as an alias for `{mode:"named", company_name}`; UI name-box maps to `merge_target` directly.
2. **MCP** — two options, must be decided; symmetry argues for (b):
   a. (minimum) add `merge_target` params to the step tools where scope bites (`extract_data.filter`) — still not symmetric;
   b. (recommended) a new **`start_merge`** MCP tool whose inputSchema *is* `WorkflowStart`: `request`, `merge_target`, `origins[]`, `destination`, `run_config`, dispatching to `WorkflowManager.start_workflow` (the exact call `api/main.py:662-673` makes), plus a `get_gate_status`/`submit_feedback` pair mirroring `/api/workflow/{id}/status|feedback`. Until then, MCP must be documented as unable to start runs — do not fake symmetry.
3. **UI** — replace name-box/Advanced dichotomy with an explicit mode picker (radio): *Company* (name box → `company_name`), *Whole database* (badge + confirm banner naming "all N entity groups / M tables" per DECISION §7 fact 5), *Chosen tables* (per-origin table checklist fed by `/api/connections` explore). `startWorkflow` body gains `merge_target?: {mode, company_name?, tables?}` (`api.ts:210-233`). Stop synthesizing `Merge all information about ${subject}.` inside the client (`PipelineScreen.tsx:181`) once `merge_target` lands — synthesize server-side so every surface behaves identically.

## 6. Gate/UX consequences checklist (what the selector changes)
1. Scope gate becomes **three-faced**: subject+candidates confirm (named) / whole-DB banner with N-groups/M-tables (full) / chosen-tables checklist with in-scope/out-of-scope rows (tables). `_scope_router` predicate must branch per mode; `Gates.tsx:564-660` copy made mode-conditional.
2. Final gate withheld table: new reason class `out_of_chosen_scope` + `scope_exempt` (parallel to `coverage_exempt`) so by-design non-selection is labeled, never counted as silent withholding (issue #7 / FIX-30 law); `mapping_coverage` denominator restricted to in-scope entities; `would_fail` must not fire on by-design exclusions but must still fire on real drops (test_final_approval_ack class).
3. Deps gate: mark out-of-scope subtrees, don't prune silently (same "named in the payload, never silent" rule as F3/P7).
4. Matches/mapping gates: absent-by-design entities annotated as such in per-entity reports; `matching_rules` entries for out-of-scope entities reported as "not applied".
5. Profiles/replay pin `merge_target` (new `PINNED_KEYS` entry) or replay silently re-widens scope.
6. Preflight (G-5 contract check direction) can additionally validate `tables` entries exist per origin before any LLM spend.
7. Run logs/stepper must echo the declared mode at start (`scope = …` line already exists for none/company; extend).

## 7. Evidence index (file:line)
- `src/api/main.py:218-248, 261-303, 629-679` — start model, feedback model, start handler validation.
- `src/orchestrator/workflow_manager.py:143-272, 683-793` — start_workflow; shared gate-payload builders.
- `src/orchestrator/graph.py:54-64, 282-293, 824-890, 985` — HITL_NODES, `_scope_router`, `get_initial_state` subject→merge_scope, inactive default.
- `src/orchestrator/nodes/parse_request.py:36, 168-175, 461-470, 491` — pre_set_scope precedence; LLM scope branch (the silent-scoping hazard).
- `src/orchestrator/nodes/extract_data.py:186-218, 329-462, 976` — scoped extraction, subject-id skips, family closure.
- `src/orchestrator/nodes/human_nodes.py:55-89, 124-210, 367+, 714+, 864-929` — the five gate payloads.
- `src/orchestrator/nodes/load_data.py:386-390, 540-560, 613-686, 752-930` — invariants, coverage exemption precedent, withheld truth table.
- `src/mcp_server/server.py:94-304, 359` — 7 exposed tools, dispatch, unused register_tool.
- `src/ui/frontend/src/api.ts:15-36, 210-233`; `components/PipelineScreen.tsx:59-66, 169-184, 285-318, 392-410`; `components/Gates.tsx:564-660, 777, 803-890`.
- `config/config.yaml:78-87, 117-143`; `src/mcp_server/tools/resolve_entities.py:322-336`; `src/orchestrator/profiles.py:67`.
- `.handoff/DECISION_whole_database_er_mode.md` §1,6,7,8 (2-option mandate + LLM-scoping hazard + confirm-banner mitigation); `.handoff/FIX_MASTER_LEDGER.md:96` (G-13); tests per §3.
