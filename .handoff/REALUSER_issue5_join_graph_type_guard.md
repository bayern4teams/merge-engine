# REALUSER issue #5 — join_graph inclusion-probe candidate generator lacks a column-type guard (2026-12-19)

**Symptom (log):** dozens of `DEBUG ... join_graph:515 — Inclusion-dependency parent lookup failed for <table>.created_at -> companytechnographics.techid: sqlalchemy asyncpg DataError invalid input for query argument $2: datetime.datetime(...)` in EVERY run window (08:06, 08:54, 09:xx). Wasted round-trips + log noise on the live path.

**Root cause:** the candidate generator proposes value-inclusion probes between ANY id-like target column and ANY source column, without a type-compatibility guard: a `created_at` DATETIME column is probed against a TEXT `techid` — the probe SQL can never type-check server-side (asyncpg DataError before any useful answer).

**Where a guard belongs:** candidate emission in `src/mcp_server/tools/join_graph.py` (before the probe execution near :515): skip probes whose column types are not comparison-compatible (or cast explicitly at the probe). Recorded for the fixer round; no code changed this round. Owner-flagged finding verbatim preserved in `.handoff/REALUSER_LEARNINGS_TITLES.md` #15.
