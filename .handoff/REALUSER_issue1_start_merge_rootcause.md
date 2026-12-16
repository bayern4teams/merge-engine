# REALUSER Issue #1 — "Start Merge" disabled ("merge request is null") — ROOT CAUSE VERIFIED

Date: 2026-12-16 · Branch: `feat/part1-fixes` · Mode: owner-operated real-user run; agent side strictly read-only.
Method: 4 independent agent investigations across 2 dispatches + owner-side mechanical re-verification of every load-bearing claim. No claim rests on docs, comments, or memory.

## Symptom
Owner configured origin+destination (Setup tab), checked "Full re-merge" (Pipeline tab). "Start Merge" stays disabled. Owner-reported message: "merge request is null". Owner recalled a prior fix: supply no company name ⇒ merge whole databases.

## Root cause — verified
1. **Gate is deliberate, client-side:** `canStart = origins.length > 0 && !!destination && (advancedOpen ? request.trim().length > 0 : companyName.trim().length > 0)` — `src/ui/frontend/src/components/PipelineScreen.tsx:256-259`; button `disabled={!canStart || running || busy}` (`:349`); `onStart` early-returns on blank (`:148-149`). Blank company name in default mode ⇒ disabled **by design**. (Owner re-verified: lines read directly.)
2. **Server-side floor:** `POST /api/workflow/start` rejects blank request with 400 `"Request text is required."` — `src/api/main.py:620-621`. `subject` is optional on the wire; there is no company-name field — the request text is the only filter, classified downstream. (Owner re-verified: lines read directly.)
3. **The literal string "merge request is null" exists nowhere in `src/`** (owner case-insensitive grep). Nearest real strings: preflight `"No merge request was given, so there is nothing to interpret."` — `src/orchestrator/nodes/preflight.py:278-280`; and the 400 above.
4. **"Full re-merge" is orthogonal to the gate:** `full_remerge` → `initial_state["force_full_extraction"]` (`workflow_manager.py:151,252`) → extract ignores watermark, rereads whole tables (`extract_data.py:477-483`). It never enables/disables Start. (Two agents, consistent.)

## Owner-memory check — corrected with evidence
- **"No company name ⇒ whole-database merge" exists in NO committed version.** Default mode has required a non-blank company name since `69c0e3b` ("Phase 3: full table coverage via deterministic entity grouping + subject-first UI", 2026-08-10). Blank/required request-text gating existed since `2a48845` (v1 checkpoint, 2026-08-01). Gating bytes unchanged from `69c0e3b` → HEAD (pickaxe `-S` verification by git-history agent; recent-touch log reproduced by owner).
- **"No change at all" — refuted in precisely this sense:** the gating *expression* is indeed unchanged since `69c0e3b`, but `69c0e3b` **is** the change — it introduced the company-name-required default mode. History before 2026-08-01 is unrecoverable (`2a48845` is self-described as a checkpoint of ~a month of uncommitted work); if the owner's remembered fix predates that, it left no trace in this repo.
- **Reconciliation:** the remembered behavior matches the **API/bench path** — a request *text* naming no company ("merge all companies and people…"). In the current UI that maps to **Advanced mode + explicit whole-DB text**, not a blank default-mode field.

## Bench question — "did the tests/benchmark resolve ALL entities, not one?"
**YES — owner-machine-recounted this session:** 77 `run.json` files under `.tmp/benchmark_runs/*/*/run.json` → **76 `request_id="full"`, 1 `scoped`** (the lone scoped run: `google_v1/20261125-1529_2d1101e_stage0g_scoped`, a stage-development smoke). The `full` texts name **all** entity groups of each suite (machine-read from retained `bench/truth/steps/parse_request.json`): e.g. linkedin `"merge all companies and people from the linkedin export into the destination"` (targets company+person; bench agent read **9,171 unique records = 3,042 company + 6,129 person** from that run's `records.csv`). Subject/scope filtering applies only to `scoped` variants (`scope.active=True`), essentially never run. Driver: `.tmp/bench_tools/run_driver.py:175` (`--request` default `full`), `:211` (loads `parse_request.json`), `:224-230` (body = variant text + `full_remerge: True`).

## Recipe — the owner's 6 runs (verbatim `full` texts, machine-read this session)
Setup per run: configure that run's origin DB(s); destination = `final_db` + that run's schema. Pipeline: open the **Advanced** toggle, **leave company name blank**, paste the text, keep **Full re-merge** checked.
1. diffbot → "merge all companies and persons from the diffbot scrape into the destination"
2. zoominfo → "merge all companies and people from the zoominfo export into the destination"
3. linkedin → "merge all companies and people from the linkedin export into the destination"
4. diffbot+zoominfo → "merge all companies and persons from the diffbot scrape and the zoominfo export into one destination"
5. diffbot+linkedin → "merge all companies and persons from the diffbot scrape and the linkedin export into one destination"
6. diffbot+zoominfo+linkedin → "merge all companies and persons from the diffbot scrape, the zoominfo ETL and the linkedin export into one destination"

These are the bench-proven request semantics (unrestricted scope ⇒ all discovered entity tables). First live run will confirm end-to-end in the UI.

## Provenance & honest gaps
- Five independent investigations: batch-1 UI agent (clean, claims owner-reverified), batch-2 backend agent (**stream degenerated mid-report; only its intact prefix used, and it matched the other agents**), bench-evidence agent (clean), git-history agent (clean), UI-replica (failed — repetition loop, discarded; nothing unique relied on it).
- Owner-side re-verifications this session: `canStart`/`onStart`/auto-text lines; the 400 string; absence of "merge request is null"; `69c0e3b` existence + PipelineScreen touch log; 77/76/1 run recount; per-suite `full` texts.
- Not verifiable: pre-2026-08-01 history; any box-side check (box SSH currently denied) — all evidence is local and machine-read.
