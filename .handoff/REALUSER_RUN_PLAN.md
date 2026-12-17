# REAL-USER UI RUN — fixed plan (owner-operated, visible browser)

**Goal:** run the merge-engine app as a real user through the real Gradio UI for 6 origin
combinations, each writing to its OWN cloned schema in `final_db` (shared DB, `10.10.9.41:5432`).
Owner is the operator (clicks every gate, sees everything). Agent = launcher + copilot + verifier +
diagnostician. **No code changes. No global constant/gate edits.**

---

## 1. Operating model (agreed with owner)
- Owner is the **sole operator**. I launch the app and open a **real visible browser**
  (`google-chrome`, `DISPLAY=:0.0` confirmed, browser installed) on the owner's desktop → `localhost:7881`.
  Owner clicks through every gate. Owner sees everything.
- I do **NOT click in parallel** (no session collision / state fighting). My role: launch, prepare
  schemas + sources, pull gate payloads/analysis, verify destination, diagnose.
- "Shared session" = ONE app server instance, ONE run per combo. Owner clicks; I read the same run's
  server-side state + destination DB. **Run #1 proves** whether run state is server-side readable by me
  (true sharing) or per-browser-session (fallback: owner drives + pastes, I analyze from DB).

## 2. Binding behavioral rule (owner instruction, 2026-12-11)
At **every gate**, when the owner sends an issue they see or asks a question, I answer it
**independently**: reproduce/verify it → find the **real cause and real root** → back it with evidence
(code path, data, run state, DB query) → report plainly. If I cannot reach the root, I say so and state
exactly what is needed. **No surface answers, no guessing, no "looks fine".** Every claim traces to a check.

## 3. The 6 runs (each → its own cloned schema, zero rows, then data imported)
Pre-create 6 schemas in `final_db` by cloning `mobin_schema_v8`'s structure (tables+columns, ZERO rows):
> **2026-12-17 note (issue #3):** preflight PROVES writability by `CREATE TABLE` in the target schema and never creates the schema itself — so each `v8_*` schema MUST exist before Start Merge. A plain `CREATE SCHEMA IF NOT EXISTS v8_...;` is sufficient (the app creates its tables at load time); the mobin_schema_v8 structure-clone variant also works and additionally activates destination-contract reconciliation. See `.handoff/REALUSER_issue3_preflight_writable_schema.md`.


| # | origin(s) | target schema |
|---|---|---|
| 1 | diffbot | `v8_diffbot` |
| 2 | zoominfo | `v8_zoominfo` |
| 3 | linkedin | `v8_linkedin` |
| 4 | diffbot + zoominfo | `v8_diffbot_zoominfo` |
| 5 | diffbot + linkedin | `v8_diffbot_linkedin` |
| 6 | diffbot + linkedin + zoominfo | `v8_diffbot_zoominfo_linkedin` |

Sources (confirmed): diffbot = `postgres:5401`, zoominfo = `ClickHouse:8101`, linkedin = `ClickHouse:8104`.
**Run #1 confirms which tables the loader actually writes** — clone the structure it really uses, not
blindly all 32 (views `vw_dq_*` + dated snapshots `entity_history_*` may be dead artifacts if cloned empty).

## 4. Per-run procedure
1. I verify target schema exists (clone, zero rows) + sources/dest configured in the UI.
2. App running; owner-driven browser at `:7881` (I open it, or owner opens it — owner's choice).
3. Owner drives: configure origin+destination, advance through gates.
4. **At each gate:** I paste the full payload (mappings / candidate merges / invariants / row counts)
   for the owner to check. Owner confirms/corrects, or sends an issue/question.
5. **If owner flags an issue or asks a question → I diagnose the real root cause (evidence-backed) and
   report; owner decides.** (Rule §2, binding.)
6. After load: I verify the destination schema (tables, row counts, entity coverage, NO leakage to
   `public`), pull `scores.json`/`final_status.json` if produced.
7. Memory discipline unchanged: `10G` cage for heavy runs, availability gate (≥13 GB for heavy/comps),
   `MEM_ABORT` policy. Owner keeps eyes on OOM/memory.

## 5. Validation-first (run #1 is the gate for runs #2–#6)
Run #1 (diffbot → `v8_diffbot`) must prove, before any further run is committed:
- (a) the app **honors the destination `schema_name`** (writes to `v8_diffbot`, NOT `public`) — verified
  at `graph.py:957` (`schema_name or "public"`) but proven live here;
- (b) whether run state is server-side readable by me (true sharing) or per-browser-session;
- (c) which tables the loader actually creates/writes (so the clone matches reality, not 32 blindly);
- (d) this laptop can reach box ClickHouse `:8101/:8104` + libpostal `:6901` + LLM endpoint.
If (a) fails or the schema is ignored → **stop, rethink, do NOT burn 6 runs.**

## 6. Safety / invariants (frozen)
- `mobin_schema_v8` (32 tables) is the **clone source / reference only — never written to.**
- No code changes; no global constant/gate edits; ceilings/thresholds unchanged unless owner rules.
- Evidence frozen for reviewer; each issue's root cause saved to a file for the reviewer.
- One app instance; runs serialized; no parallel clicking.

## 7. Deliverables
- Per run: destination schema verified (tables, rows, entity coverage), gate payloads reviewed, any
  issue root-caused in a file.
- Final: summary table of 6 runs (schema, rows written, gates passed, issues + real root causes) → reviewer.

## 8. Open items confirmed live on run #1 (not guessed)
- Does the loader honor `schema_name`? Is run state shared? Which tables written? Network reachability?

---
**Status: plan fixed. Awaiting owner "go" to launch run #1 (diffbot → `v8_diffbot`) as the validation run.**
