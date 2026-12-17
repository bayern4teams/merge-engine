# REALUSER issue #2 — run #1 stopped at preflight: destination password auth failure (2026-12-17)

**Workflow:** `wf_5ef1d278` · **Verdict:** run stopped BEFORE reading any data (preflight fail-fast — correct app behavior; NOT an ER/gate failure; no destination write).

## Log evidence (from `.tmp/app_ui.log`, secrets redacted)

- `preflight merge request OK`
- `preflight origins configured OK — 1 origin(s)`
- `preflight origin 'origin_1' reachable OK — postgres` ← origin credentials ACCEPTED
- `preflight destination configured OK — postgresql → final_db` ← destination parsed fine
- `preflight destination reachable FAILED — PermanentError: connection to server at "10.10.9.41", port 5432 failed: FATAL: password authentication failed` ← the failure
- `preflight LLM reachable OK`, `preflight disk space OK — 11408 MB free`
- `Node 'preflight' failed unrecoverably: 1 preflight check(s) failed…`

## Code path (verified this session, file:line)

- UI Setup form HAS a destination password field and forwards exactly what is typed: `src/ui/frontend/src/components/SetupScreen.tsx:44, :70, :81` (`password: v.password / dest.password`).
- API models default `password: str = ""` (`src/api/main.py:132, 150, 163, 178`) — an empty field is submitted as empty string, not an error.
- Destination connector authenticates with ONLY the submitted config: `self._config.get("password", "")` (`src/mcp_server/connectors/postgresql_destination.py:168`).
- **No fallback to `.env`/`config.yaml` for destination credentials in UI mode** — `config/config.yaml` destination section is a placeholder (`host: ""  # Provided at runtime via UI`).
- Network path previously proven healthy (TCP probes to `10.10.9.41:5432` open, this session's earlier work).

## Conclusion (evidence-bounded)

The destination credentials submitted from the Setup form were rejected by the `final_db` Postgres server (auth failure is server-side, i.e., wrong user/password combination). Same-path origin credentials passed, so the UI→wire path itself works.

## Open — owner-side, to be confirmed (deliberately NOT recorded here)

Which DB **user** was entered for the destination and whether the **password field was filled/correct** (owner must not paste secrets into chat; a yes/no + user name suffices).

## Next step

Owner re-checks destination user + correct `final_db` password in the Setup tab and restarts run #1. If the failure persists with confirmed-correct credentials, next investigation = the form→wire path for special characters in the password field (not yet implicated by any evidence).

## Follow-up 2026-12-17 — credential hunt (mechanical, values never printed)

Owner asked the assistant for the correct credential. **Assistant never possessed it** — every artifact keeps destination auth `[REDACTED]`, and the Setup form stores nothing locally. Local exhaustive check:
- `.env` keys: LLM/Langfuse/embedding/reranker + `ER_TEST_PG_*` only. Match-check (values not printed): `ER_TEST_PG_HOST` = 10.10.9.41, `PORT` = **5401**, `DB` = **testdiffbot**, `USER` = postgres ⇒ those are the DIFFBOT ORIGIN credentials — which is why origin preflight passed. They are NOT final_db's.
- `config/config.yaml` destination section: runtime placeholders (host "" — provided via UI); no stored final_db auth.
- Box lookups blocked: `benchmark@10.10.9.41` and `template@10.10.9.42` both `Permission denied (publickey,password)` from this laptop today.
⇒ The final_db (5432) password must come from the owner's provisioning records, whoever set up the final_db stack on .41, or the dbig collector configs on .42 (its collectors connect to the databases by design). Once owner re-enters it in the Setup tab, re-run #1; if a *correct-according-to-owner* credential still fails, reopen this file for the form→wire path investigation.
