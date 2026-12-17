# REALUSER issue #3 — preflight "destination writable" rejects a not-yet-existing destination schema (chicken-and-egg) (2026-12-17)

**Workflow:** `wf_f7317c1b` @ 08:02:45 (rerun of #1 after the credential fix — `destination reachable OK` this time, so issue #2 is resolved by owner's correct password).
**Verdict:** run stopped BEFORE reading any data. Destination schema `v8_diffbot` does not exist yet, so the write-probe cannot create its probe table.

## Log (verbatim, `.tmp/app_ui.log`)

```
preflight destination reachable        OK — postgresql
preflight destination writable         FAILED — Cannot create tables in the destination — the merge would fail at the very last step. schema "v8_diffbot" does not exist
LINE 1: CREATE TABLE "v8_diffbot"."_merge_engine_preflight_probe" (i...
Node 'preflight' failed unrecoverably: 1 preflight check(s) failed, so the run was stopped before reading any data.
```

## Root cause (code-verified this session, file:line)

- `src/orchestrator/nodes/preflight.py:145-171` (`_probe_postgres_writable`): takes `schema = cfg.get("schema") or "public"` (`:155`) and executes `CREATE TABLE "<schema>"._merge_engine_preflight_probe` (`:168`) inside a rolled-back transaction. **It never creates the schema itself** — so a fresh (intentionally not-yet-existing) schema can never pass its own writability gate.
- The ONLY `CREATE SCHEMA IF NOT EXISTS` in the entire `src/` tree is `src/mcp_server/connectors/postgresql_destination.py:1464`, executed on the ER-bootstrap path (`self._er_schema`, `er_entity_version` tables) — i.e., at WRITE time, which preflight prevents from ever being reached.
- **Correction to an earlier assistant claim** (session record step: "app creates destination schema itself; no pre-creation needed", citing `:1464`): that is true only for the connector write path, NOT for the preflight probe, which gates first. Record corrected here per policy.

## Owner-side unblock (no code change)

Create the schema once before the run, in any SQL client against `final_db` with a user that has CREATE on the database (owner holds the credential):

```sql
CREATE SCHEMA IF NOT EXISTS v8_diffbot;
```

Same one-liner for the later runs' schemas (`v8_zoominfo`, `v8_linkedin`, `v8_diffbot_zoominfo`, `v8_diffbot_linkedin`, `v8_diffbot_zoominfo_linkedin`). Then press Start Merge again.

## Fixer proposal (RECORDED, NOT IMPLEMENTED — per owner's no-code-change rule this round)

In `_probe_postgres_writable`, execute `CREATE SCHEMA IF NOT EXISTS "<schema>"` inside the SAME probe transaction before the probe table. Postgres DDL is transactional, so the existing rollback still guarantees "destination untouched afterwards" — a schema created by the probe vanishes with the rollback unless the real load later creates it for real. One-line change at `preflight.py:~167`; would make fresh-schema destinations work by design instead of requiring manual pre-creation. Awaits owner decision / next fix round.
