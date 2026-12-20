# SCOPE PLUMBING MAP — merge-engine @ 03d25b7 (feat/part1-fixes)
Read-only investigation for the 3-mode scope feature (A: named company · B: whole DB · C: chosen tables).
All file:line evidence verified against on-disk bytes this session. Ground rules: `.handoff/DECISION_whole_database_er_mode.md` (D-1…D-7, §8 fact 1 = the LLM re-scoping hazard), `.handoff/FIX_MASTER_LEDGER.md` conventions.

## 1. The wire today (request → state)

### REST API
- `POST /api/workflow/start` — `src/api/main.py:629-679`.
  - Guards: blank `request` ⇒ 400 (`:631-632`); empty `origins` ⇒ 400 (`:633-634`); no destination ⇒ 400 (`:635-636`). **`subject` is NOT required — no subject-required 400 exists** (task premise checked: it doesn't; only UI gates a blank name).
  - Body model `WorkflowStart` — `src/api/main.py:218-248`: `request:219`, `subject: str|None = None:226` (comment: subject-first Phase 3.3 — scope derived from the name, LLM not consulted for scope), `origins:227`, `destination:228`, `profile_name:230`, `save_as_profile:232`, `full_remerge:236`, `conflict_policy:240`, `matching_rules:246`, `run_config:248`.
  - Delegation: `get_manager().start_workflow(..., subject=body.subject)` — `:662-673`.

### workflow_manager
- `start_workflow` def — `src/orchestrator/workflow_manager.py:143`; `subject` docstring `:184-188`; forwards `subject` into `get_initial_state` at `:212-222` (call block ends `subject=subject,`).
- Gate-skip reporting: an unscoped run reports `human_review_scope` as skipped — `:595-603` (`not (values.get("merge_scope") or {}).get("active")`).

### initial state — the single construction point of merge_scope
- `get_initial_state` — `src/orchestrator/graph.py`, UI branch (origins+destination given):
  `subject_clean = (subject or "").strip(); merge_scope = {"active": True, "subject": subject_clean, "scope_type": "company"} if subject_clean else {"active": False, "subject": "", "scope_type": "none"}` — **`graph.py:879-884`**, stored into state at `:890`.
  - Note: subject mode **hard-codes `scope_type="company"`**.
- Legacy Config-object path always sets inactive scope — `graph.py:985`.
- State schema: `merge_scope: dict[str, Any]` declared `graph.py:552-554` ("{active, subject, scope_type}. When active, scope planning, extraction and dedup all restrict to the subject"). Also `scope_plan` (`:591-596`), `scoped_out_entities` (`:540-550`).

### Intent parsing (request text → merge_scope) — parse_request
`src/orchestrator/nodes/parse_request.py`:
- `_INACTIVE_SCOPE = {"active": False, "subject": "", "scope_type": "none"}` — `:36`.
- **pre-set-authoritative rule**: `pre_set_scope_raw = state.get("merge_scope"); pre_set_scope = dict(raw) if isinstance(raw, dict) and raw.get("active") else None` — `:168-175`. ⚠ Exactly the decision-doc §8-fact-1 constraint: a *preset inactive* scope (blank subject) is treated as **None**, so the LLM branch still runs.
- Profile-cache reuse: fingerprint includes `subject` of pre-set scope + request + destination — `:188-207`; cache-hit returns `pre_set_scope or cached.get("merge_scope", _INACTIVE_SCOPE)` — `:210`. No-schemas path `:243`.
- LLM branch: `if pre_set_scope is not None: merge_scope = pre_set_scope else: merge_scope = {"active": bool(subject) and scope_type not in ("","none"), ...}` — **`:461-470`**. This is where free text can silently scope a whole-DB run (Danger 2; §8 fact 1 CONFIRMED at bytes).
- LLM-failure fallback: `merge_scope = pre_set_scope or dict(_INACTIVE_SCOPE)` — `:491`.
- Scope logged: `"scope = %s"` active-vs-none formatting — `:403-408`.
- Subject word feeds destination-contract rename strip (FIX-19/51) from `merge_scope["scope_type"]` — `:351-355`.
- Every discovered table must remain in entity_tables or `ValueError` — `:377-397` (grouping membership is authoritative; LLM only names groups).
- `subject_prefix` dependency note: the planned alias-strip (FIXER_patch_subject_prefix_strip.md) keys off `scope_type`; with no subject (mode B/C) `subject_word=""` ⇒ strip variants collapse to plain names.

## 2. merge_scope consumers (active vs inactive semantics today)

| Consumer | file:line | active | inactive |
|---|---|---|---|
| Graph routing | `graph.py:282-294` `_scope_router`; edges `:489-497` | +plan ⇒ `human_review_scope` gate; human edits state `scope_plan` (`human_nodes.py:124-146`, feedback replaces plan `:139-142`) | straight to `extract_data`, gate never entered |
| plan_scope node | `nodes/plan_scope.py:26-34` | builds `scope_plan` via `plan_scope_impl` (`mcp_server/tools/plan_scope.py:800`, `probe_subject_candidates:1065`) + join graph | returns `scope_plan:{}` (`:29-31`) ⇒ whole tables |
| extract node | `nodes/extract_data.py` | active-but-empty-plan ⇒ **fail loudly, stop run** (`:195-217`); only planned tables, un-planned skipped (`:359-373`); dependent entities filtered by subject seed values (`:239-300`, `:622-634`); subject family closure `_close_subject_family` via verified self-edges (`:725-740`, impl :976); `scoped_out_entities` bookkeeping (`:218-224`,`:334-341`) | whole-table reads exactly as before (module docstring `plan_scope.py:6-7`) |
| resolve node | `nodes/resolve_entities.py:377` passes `subject=merge_scope.subject or None` into `resolve_entities_impl`; destination-row injection `_inject_subject_destination_rows` gated `:620-624` (inactive ⇒ no-op) | subject-stripped normalization in scorer (`tools/resolve_entities.py:843,868-873,1022-1028`); destination dedup rows injected | plain scorer; no injection |
| map_fields node | `nodes/map_fields_node.py:283-284` | `subject_word = scope_type` for FIX-19 strip variants | `subject_word=""` |
| load node | `nodes/load_data.py` | zero-auto-merge guardrail `_scoped_merge_guardrail_failure` (`:54-91`, called `:1127`) can pause the load; reconciliation red-flag context uses `subject_entity` (`:120-121`, `:221`) | guardrail returns None (`:63-64`); **destination writes are scope-agnostic** — `grep scope src/mcp_server/tools/load_data.py` = 0 hits: the load writes whatever the pipeline produced; scoping only ever constrained extraction upstream |
| profile cache | `profiles.py:44-52` — `merge_scope` is part of the cached `entity_tables` bundle; `capture_from_state` `:303`; fingerprint subject input `parse_request.py:196` | | |

## 3. MCP tool surface (`src/mcp_server/`)
- **There is NO start/merge workflow tool.** Registered tools (`server.py:348-356`, schemas `:94-277`): `discover_schema`, `extract_data`, `resolve_entities`, `unify_entity_group`, `map_fields`, `load_data`, `extend_schema`. All are *stage-level*; scope never crosses the MCP wire as a first-class concept.
- Scope drift to fix regardless: `resolve_entities` MCP inputSchema (`:161-175`) exposes only `entity_type`+`records`, while the handler `resolve_entities_impl` accepts `subject` (`tools/resolve_entities.py:836-843`, doc `:868-873`). Dispatch passes the raw args dict positionally (`server.py:303`) — only dict-taking handlers like `extract_data_handler` (`tools/extract_data.py:151`) match that call shape.
- `plan_scope_impl` / join-graph / entity_extraction_v3 subject anchoring (`tools/entity_extraction_v3.py:63-109`) are **imported directly by orchestrator nodes, not exposed as MCP tools** — no `register_tool` call sites exist outside `server.py:359`.
- Consequence for the owner's "identical options" rule: today UI ⊃ API (company box vs optional subject) and MCP ⊅ either. A 3-mode feature needs an explicit decision: either a new workflow-level MCP tool mirroring `/api/workflow/start`, or a documented parity waiver.

## 4. UI (`src/ui/frontend/src/`)
`components/PipelineScreen.tsx`:
- Default mode: `companyName` state `:65`; text input `:297-304` (disabled when advanced open).
- **Blank-name gate**: `canStart = ... (advancedOpen ? request.trim().length>0 : companyName.trim().length>0)` `:282-285`; `onStart` re-guard `if (advancedOpen ? !request.trim() : !subject) return;` `:169-170`.
- Start body `:181-186`: default synthesizes `request = "Merge all information about ${subject}."` **and sends `subject`** (`subject: advancedOpen ? undefined : subject`); advanced mode sends free text with **no subject** ⇒ falls into the LLM scope branch (§1, parse_request:461-470) — the Danger-2 path.
- **FIX-31 banner `:398-415`**: explicitly tells users "a blank box is never a whole-database merge" and directs whole-DB runs to Advanced free text. This banner is the current UI contract that Option B supersedes.
`components/AdvancedPanel.tsx`: `AdvancedState` `:8-19`, `buildRunOverrides` `:33-62` emits ONLY `run_config` + `matching_rules`. Scope fields must NOT ride here — they belong top-level on the start body, like `subject`.
`api.ts`: `startWorkflow` body type `:210-235` (`subject?: string` documented at `:212-215`) — the frontend wire twin of `WorkflowStart`.
- **No frontend tests exist at all** (`find src/ui/frontend -name '*.test.*'` → none) ⇒ the blank-name guard is pinned by zero tests; UI-mode change breaks nothing test-wise.

## 5. Test inventory pinning today's gating
- `tests/unit/test_subject_mode.py:16-64` — 5 tests: subject ⇒ `{active:True, subject, scope_type:"company"}` (:17-28); strip (:30-37); **no subject ⇒ inactive (:39-45); blank/whitespace subject ⇒ inactive (:47-57)**; subject-without-origins still ValueError (:59-64).
- `tests/unit/test_parse_request_node.py` — `TestSubjectFirstMode:816`: pre-set beats LLM guess `:842`; survives LLM failure `:866`; survives no-schemas `:884`; **inactive pre-set does NOT suppress LLM extraction `:905`** (this is the test any explicit "full" signal must NOT break — it pins that *omitted* subject leaves LLM authority; the new explicit mode must be distinguishable from an omission). Plus scope-capture tests: company scope captured `:285`, general request inactive `:315`, subject-without-scope-type inactive `:334`, LLM failure ⇒ inactive `:448`.
- `tests/unit/test_api.py` — blank request ⇒ 400 `:91-96`; no origins ⇒ 400 `:100-106`; scope-plan feedback round-trip `test_feedback_passes_scope_plan` ~`:161-183`.
- `tests/unit/test_extract_data_node.py` — scoped extraction `:680+`; unchecked scope row skipped `:792`; **active-with-no-plan fails loudly `:1409-1436`**; scoped_out separate from missing/failed `:1438-1464`.
- `tests/unit/test_load_data_node.py:474-534` — scoped zero-auto-merge guardrail blocks; healthy scoped run not blocked.
- `tests/unit/test_dest_dedup.py:42-147` — destination row injected w/ id `:42`; **inactive scope injects nothing `:83`**.
- `tests/unit/test_f6b_subject_family_closure.py:143-326` — self-links/closure only in subject-match mode.
- `tests/unit/test_fix_mapping_slice_2026_12.py` — subject-prefix strip via scope word (FIX-19/51 surface).
- Integration: `tests/integration/test_boeing_full_pipeline.py:80` / `test_full_pipeline_manual.py:72` use free-text whole-population requests (bench `full`-text class).

## 6. SEAMS for the 3-mode field (mode: named|full|tables, tables: []) — zero-breakage path

Design constraint (decision §8 fact 1): blank subject alone does NOT guarantee whole-DB — an **explicit, server-respected signal** is required. The wire can carry it next to subject/request without touching either:

1. **API wire**: add `scope_mode: Literal["named","full","tables"] | None = None` + `scope_tables: list[dict] = []` to `WorkflowStart` (`main.py:226` neighborhood). `None` ⇒ today's exact semantics (subject present ⇒ named; absent ⇒ LLM decides) — existing clients byte-compatible; keep validating: `full`/`tables` still require non-blank `request` (parse_request needs text for naming), `named` requires non-blank subject, `tables` requires ≥1 table ref.
2. **workflow_manager**: forward both through `start_workflow` (`:143` sig, `:212-222` call) — pure pass-through.
3. **get_initial_state (`graph.py:879-884`)**: single construction point of `merge_scope`. Extend the dict with `mode` (+ `tables` for C): `named` ⇒ today's active dict + `mode:"named"`; `full` ⇒ `{"active": False, ..., "mode": "full", "explicit": True}`; `tables` ⇒ inactive + `mode:"tables"` + table list. Modes B/C keep `active=False` ⇒ **every consumer in §2 stays inert by construction** (plan_scope no-op, extract whole-tables, no guardrail, no injection, router skips gate) — no consumer edits needed.
4. **THE one real semantic fix — parse_request LLM suppression** (`:461-470`): when `state["merge_scope"].get("explicit")` (mode full/tables), take the `pre_set`-style authoritative path *even though inactive*: force `merge_scope = _INACTIVE_SCOPE`-shaped value with `mode` preserved and do **not** run the `active = bool(subject) and ...` LLM branch. Distinguish explicit-full from omitted-subject so `test_parse_request_node.py:905` (omitted subject leaves LLM authority) stays green. Add `mode`/tables identity to the `entity_tables` fingerprint (`:188-207`) and extend the `CACHEABLE_STAGES["entity_tables"]` bundle (`profiles.py:44-52`) so a profile replay can never mix modes.
5. **Mode C (tables) selection seam**: the authoritative membership is `entity_tables`/`target_entities` produced by parse_request's grouping (orphan-check `:377-397` forbids dropping tables *from grouping* — but downstream consumers only read `entity_tables`). Cleanest cut: right after `_finish` (or on the cache-hit return `:207-219`), when `mode=="tables"`, filter `entity_tables` to the chosen (origin_id, table) pairs, re-derive `target_entities`/`explicit_target_entities`, and record the drop in `table_selection_notes`. Extraction/load then scope themselves with zero further change (they iterate `entity_tables`). Optionally surface a confirmation gate reusing `human_review_scope` machinery (`human_nodes.py:124-207`, Gates.tsx `ScopeBody:554-770`) — today no gate exists for an unscoped run (`_scope_router:282-294`), so a tables-mode confirm gate is a router extension, not a rewrite.
6. **UI**: replace the default-box/advanced binary with a 3-way selector on PipelineScreen: named ⇒ existing box (body gains `scope_mode:"named"`, keeps `subject`); full ⇒ no name needed, gated behind a confirm banner naming "all N entity groups / M tables" (options-agent mitigation; rewrite the FIX-31 banner `:398-415` which currently forbids blank⇒whole-DB); tables ⇒ picker fed by a schema-discovery endpoint (check `/api/config/*/tables`-style routes in `main.py` — a databases-list route exists near test_api `:75-85`; a per-origin tables route may need adding). Per-mode `canStart` at `:282-285` + `onStart` body `:181-186`; extend `api.ts startWorkflow` type `:210-235`. `AdvancedPanel.buildRunOverrides` untouched (scope is top-level, like `subject`).
7. **MCP**: to honor UI/API/MCP symmetry, either (a) register a `start_workflow` MCP tool whose inputSchema mirrors the extended `WorkflowStart` (scope fields included), or (b) minimum: fix the existing drift — expose `subject` (+ then `scope_mode`) in the `resolve_entities` inputSchema (`server.py:161-175`), which the handler already accepts (`tools/resolve_entities.py:843`). Option (a) is the honest symmetry answer; (b) alone leaves no way to *start* a scoped/full/tables run over MCP.

### UI/API/MCP symmetry checklist (owner rule; no pre-written parity clause found in repo docs — rule taken from task brief)
- [ ] `scope_mode` values accepted identically in `WorkflowStart` (main.py), MCP start-tool schema (if added), and the UI selector; reject unknown values with the same 422-style message.
- [ ] `named` requires non-blank subject in ALL surfaces (UI gate `PipelineScreen:169-170` mirrors a server 400 that today does NOT exist — add it once, reuse everywhere).
- [ ] `full` suppresses LLM subject activation identically (it's server-side, so automatic — but the run log line `parse_request.py:403-408` must show `scope = full (explicit)` for auditability on every surface).
- [ ] `tables` payload shape identical (`[{origin_id, table}]`) in REST body, MCP schema items, and picker state; unknown table ⇒ same validation error.
- [ ] `request`-text still required in all modes (naming/classification), identically enforced (`main.py:631`).
- [ ] Profile fingerprint bundles `mode`+`tables` (profiles.py) so replayed profiles pin the mode.
- [ ] Gate-skip reporting (`workflow_manager.py:595-603`) extended: full mode reports "whole database selected — no scope to confirm"; tables mode reports the chosen set.

### What stays deliberately untouched
`nodes/plan_scope.py`, `nodes/extract_data.py` fail-loud, `nodes/load_data.py` guardrail, `tools/resolve_entities.py` subject normalization, `test_subject_mode.py`, `test_extract_data_node.py` scoped tests — all keyed on `active` and therefore provably unaffected by modes B/C (which keep `active=False`). The whole-database capability already exists (decision doc §7.1: bench 76/77 runs use exactly this server-side path); the feature is a *declaration* problem, not an engine problem — except seam #4, which is a genuine behavioral fix.
