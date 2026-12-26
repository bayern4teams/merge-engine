# ER Service — deployment-readiness status (2026-12-26)

Repo: /home/bayern/Projects/merge-engine @ feat/part1-fixes tip `ed7b647`. READ-ONLY audit; nothing changed.
CI at tip: **green** (gh run 51953110340, CI workflow, 2026-12-26T13:16Z, 10m14s).

## Verdict in one line

The /v1 contract surface itself is the strongest part of this service (real code, live-tested, CI-green since Nov);
what is NOT deploy-ready today is the **deployment wrapper**: destination config is UI-entered and empty in the repo,
there is no TLS/gateway story, one shared API key for all clients, and one contract guarantee (PATCH Idempotency-Key)
is silently unimplemented.

---

## 1. Complete endpoint inventory

All ER HTTP surface lives in `src/api/er_routes.py` (240 lines), mounted into the dashboard FastAPI app at
`src/api/main.py:459-461` (same process/port 7860 as the merge-engine dashboard SPA). Prefix `/v1`.
Auth on every route: `X-API-Key` header vs env `ER_API_KEY`, `hmac.compare_digest`; **unset key → 503 fail-closed**
(er_routes.py:74-79); wrong/missing → 401 before any DB touch. There are **no other ER-facing HTTP endpoints** —
no webhooks, no batch-upload, no separate health; everything below is the whole surface. All mechanics are in
`src/orchestrator/er_service.py` (1876 lines); the router is deliberately thin.

| # | Method+Path | Route (er_routes.py) | Impl (er_service.py) | Status | Notes |
|---|---|---|---|---|---|
| 1 | GET /v1/health | :102-105 | — | **real, shallow** | only checks key; no DB/Mongo probe. Docker HEALTHCHECK hits `/` not this (Dockerfile) |
| 2 | GET /v1/entity-types | :107-113 | :413-425 | **real** | unified + extension types, `store`, `table`/`collection`, provisional thresholds (:477-485) |
| 3 | PUT /v1/entity-types/{type} | :115-122 | :314-412 | **real** | 201 new / 200 same or additive / 409 unified-name / 422 validation; fields only ever added |
| 4 | POST /v1/entities:search | :124-136 | :688-724 | **real** | side-effect-free; `would_decide`, ≤10 candidates, `differing_fields`; Mongo-down → 503 EXTENSION_STORE_DOWN only for extension types (D-62) |
| 5 | POST /v1/entities:resolve | :138-153 | :623-686 | **real** | per-item idempotency (`idempotent_take` :902-967), per-attempt keys, `choice` (:1078-1131), whole-batch 503 LOAD_RUNNING + Retry-After 30 during loads (:638-643, D-49); ≤100 items (:59) |
| 6 | GET /v1/reviews/{ticket} | :155-161 | :1689-1701 | **orphan/stub** | `open_review` (:1672) has **zero callers** → no ticket is ever created → always 404. PENDING_REVIEW never produced (:543). Enrich doesn't use it; harmless but dead |
| 7 | GET /v1/entities/{type}/{id} | :163-176 | :794-856 | **real** | redirect follow (:742), ETag header, extension types read Mongo |
| 8 | GET /v1/entities/{type}/{id}/history | :178-189 | :858-900 | **real** | `since_version` filter; `er_field_history` incl. rejected attempts (LOWER_PRIORITY_REJECTED :1466,:1575) |
| 9 | PATCH /v1/entities/{type}/{id} | :191-235 | :1393+ | **real, one gap** | relaxed PATCH, survivorship decides (enrichment lowest priority, D-46), If-Match→412 (:1419-1420), write-pause 503, ETag. **GAP: `Idempotency-Key` header never read; no replay protection (see §2)** |

## 2. Contract: v12 vs v13, implementation

Lineage (docs/er_contract_v1.md / _v12.md / _v13.md + change logs): v1 (2026-11-18, enrich team) → v1.2
(2026-11-21, ER answer) → **v1.3 draft (2026-11-23, enrich answer)**. The ER team accepted v1.3 as "rev. c" and
built to it: er_routes.py:1 docstring says "the contract surface of docs/er_contract_v13.md"; acceptance is
pre-registered against "contract v1.3 (rev. c)" (.handoff/P21.acceptance.md:1). **v13 is the current contract.**
Nothing after 2026-11-26 has touched the ER surface (git §6).

v13-new requirements and their status:

| v13 requirement (section) | Status | Where | Gap |
|---|---|---|---|
| Extension types in enrich MongoDB, ER assigns ids (3.2) | DONE | er_service.py:1279-1349 (`_create_extension`, ledger-first + outbox :1350 sweep) | needs `ER_ENRICHMENT_MONGO_URI` set |
| PUT register extension type (5.2) | DONE | er_service.py:314-412; live test `test_p21_live.py` item 15 (:653) | — |
| entity-types adds `store`/`collection` (5.1) | DONE | er_service.py:413-425; unit E3 (test_p21_acceptance.py:305) | thresholds are **provisional** for types without a fitted `er_model` (:477-485, D-63) — labeled, not calibrated |
| POST entities:search side-effect-free, `would_decide` (5.3) | DONE | er_service.py:688-724; live item 12 | — |
| `choice {id}` accepted, redirect-followed, `decided_by:client` (5.4) | DONE | er_service.py:1078-1131; live item 13 (:399) | — |
| `choice {new:true}` + MATCH_APPEARED exception (5.4) | DONE | er_service.py:1087-1099 | — |
| `choice` unknown id → INVALID UNKNOWN_ID (5.4) | DONE | er_service.py:1101-1107 + `id_ever_issued` :754 | — |
| resolve_token removed; new idempotency_key per attempt (5.4) | DONE | run_resolve requires key per item (:652-663); live item 14 (:459) | — |
| 2+ candidates ≥ auto_match → AMBIGUOUS (5.4) | DONE | er_service.py:567-584 | — |
| PENDING_REVIEW never returned to enrich (5.4/9-you-7) | DONE | er_service.py:543 never produces it | reviews endpoint dead (§1 row 6) |
| Relaxed PATCH, ER final say, multi-value→extra (5.6) | DONE | er_service.py:1393-1605; live item 17 | see PATCH idempotency below |
| **PATCH `Idempotency-Key` required + replay (v12 §4.6, carried into v13 §9-we-4)** | **MISSING** | er_routes.py:191-235 reads only If-Match; `patch_entity` never calls `idempotent_take`; no test greps hit | retried PATCH re-applies (double version bump, duplicate history); contract says replay w/ `idempotent_replay:true` |
| GET history incl. rejected attempts, since_version (5.7) | DONE | er_service.py:858-900,1625; live item 18 (:525) | — |
| Change feed + redirect cover extension types; er_split table (6) | DONE | er_entity_version/er_redirect/er_split created postgresql_destination.py:1601-1740; split rows er_hooks.py:400-411; live items 19, L-hook (:610) | — |
| Whole-request 503 during merge run (5.4/8) | DONE | er_service.py:636-643 + Retry-After er_routes.py:147,152; live item 7 (:95) | — |
| No rate limit / no size limit "for our client" (8) | **stated deviation** | no rate limiting exists (fine); 64 KB/item clamp with `truncated:true`, never error (er_service.py:46-50,78) | disclosed as D-67 ("their no-size-limit ask answered with a ceiling we state") — enrich must accept the 64 KB ceiling |
| Regenerate `er_service_openapi.json` for v13 (front matter; their §9.2) | **BLOCKED** | file never arrived from enrich | acceptance item 1 BLOCKED per docs/NIGHTLY_REPORT_2026-11-24.md:28 |

Overall v13 implementation ≈ **95%** of contract behavior; the two honest holes are PATCH idempotent-replay
(unimplemented) and the openapi file exchange (external).

## 3. Deployment artifacts

- **Dockerfile** (repo root, 3-stage node+python build): serves `python -m src.main --mode gradio --port 7860`
  = dashboard SPA + `/v1` in ONE process. `EXPOSE 7860`; HEALTHCHECK curls `http://localhost:7860/` (the SPA
  root, not `/v1/health` — ER readiness is NOT in the container health gate).
- **docker/app-compose.yml**: single `app` service, `ports: 7860:7860`, `env_file: ../.env`. No Postgres/Mongo
  services — both are external prerequisites.
- **Required env (all via .env; config.yaml resolves `${VAR}` — src/utils/config_loader.py:24,413-420):**
  - `ER_API_KEY` — unset ⇒ every `/v1/*` request 503 (fail-closed, er_routes.py:74-79).
  - `ER_ENRICHMENT_MONGO_URI` (+ `ER_ENRICHMENT_MONGO_DB`, default `enrichment_entities`) — unset ⇒ service runs
    WITHOUT extension-type capability (er_routes.py:60-71); Mongo DB must be pre-created for writes.
  - Destination Postgres credentials — `config/config.yaml` `destination:` block is **empty and `type: clickhouse`**
    (config.yaml:16-23); `_get_destination_connector({})` (er_routes.py:53-55 → load_data.py:1242-1260) falls back
    to that global config ⇒ **a deploy must fill destination type: postgresql + host/user/pass/db (via `${VAR}`
    placeholders) before /v1 can answer anything.** Today it only "works" when a human typed the destination into
    the UI in a live session — not a server-deploy posture.
  - Not needed for /v1: `LLM_API_KEY` (no LLM import anywhere in er_service.py; scoring is
    Fellegi-Sunter `_score_pair` with the persisted `er_model` row, er_service.py:509,475-478).
- **DB bootstrap:** `build_service()` calls `connector.ensure_er_side_tables()` (er_routes.py:56-58 →
  postgresql_destination.py:1586-1740): idempotent DDL for `merge_engine.{er_entity_version, er_redirect,
  er_idempotency, er_enrichment_record, er_model, er_review, er_type_registry, er_field_history, er_split,
  er_extension_outbox}` (+ entity_map). Read-only consumer role snippet: docs/er_readonly_role.sql.
  `purge_er_idempotency(days=30)` exists (postgresql_destination.py:1762) but **nothing schedules it**.
- **CI**: `.github/workflows/ci.yml` runs `scripts/check.py all` → pytest over tests/unit+integration+part1
  (check.py:200-208). ER coverage in CI = the **7 mocked acceptance tests** `tests/part1/test_p21_acceptance.py`
  (E2 auth fail-closed, E3 entity-types shape, E4 relaxed-PATCH/412/ETag over TestClient; wired by commit 490076f).
  The **18-test live tier** `tests/part1/test_p21_live.py` is env-gated (`MERGE_ENGINE_LIVE_DB=1`,
  p21_live_harness.py:32) and **never runs in CI** (no Postgres/Mongo services). Against real PG+Mongo the reviewer
  independently ran it green: 17 passed (2026-11-25 review, .handoff/P21.review-feedback.md), incl. SQL counts,
  direct Mongo queries, HTTP round-trip, crash-injection.
- **Ops docs/runbook**: none found (grep `/v1` across docs/User_Guide.md, docs/architecture/*, docs/INDEX.md → no
  hits). Closest: `.env.example:49-66` (env doc), `docs/er_readonly_role.sql`, `docs/NIGHTLY_REPORT_2026-11-24.md`
  (measured numbers + per-item status), `.handoff/P21.acceptance.md` + `P21.review-feedback.md`.

## 4. Runtime dependencies for enrich traffic

- **Postgres destination (the unified DB + `merge_engine` schema)**: hard requirement; all ledger/history/
  idempotency/side tables live there; service connects as a read-write app role (it writes).
- **MongoDB (Enrichment Entity Store, db `enrichment_entities`, one collection per extension type)**: needed only
  for `store:"enrichment"` types. D-62 isolation: Mongo down → extension ops 503 EXTENSION_STORE_DOWN
  (Retry-After 30), unified resolve/search/get/patch unaffected (er_routes.py:129-148, er_service.py:726-740).
- **LLM at 10.10.9.45:8000**: NOT on the /v1 request path. The batch merge pipeline uses it; ER endpoints score
  with the persisted fitted model or a heuristic fallback. An LLM outage does not take down /v1.
- **Embeddings :8001 / reranker :8002 (currently DOWN)**: irrelevant to ER — zero references in er_service.py;
  config note says retrieve-then-rerank (P22) is a separate unwired work item.
- **Memory/time**: online index loads **all destination rows of each touched type into process memory** and
  rebuilds per request batch (er_service.py:441-492, prepare_batch :524-536) — RAM ≈ working set per hot type,
  and each batch pays an O(table) read. Measured on test scale: `p95=284.5ms` (100 items), `recall@5=1.00`
  (nightly report:39-40; reviewer re-measured p95=298.3ms; bar is ≤500ms). Production-size behavior is
  **unmeasured** — the one performance risk for a big deploy.
- **Write-pause coupling**: during a batch merge load the service 503s writes (advisory locks + in-process gate,
  D-49) — enrich must honor Retry-After, which the contract already requires.

## 5. Auth / security posture

Present: single shared `X-API-Key` (constant-time compare), fail-closed when unset (503); read-only DB role doc
for consumers; no secrets in tracked files (.env expansion everywhere); idempotency rows purgeable.
Missing before exposing to another team:
1. **One key for everyone** — no per-client identity, no per-tenant separation or audit trail; any key holder can
   read/write every type. (v13 §9 accepts "one internal client" — D-51 — but a team deploy means possibly many runs
   sharing one credential.)
2. **No TLS in the app** (plain HTTP :7860) and **no rate limiting** (contract expects none — still an owner call).
3. **CORS `allow_origins=["*"]`** (main.py:450-454) — dev-convenience comment admits it.
4. **Same-origin blast radius**: `/api/*` dashboard routes are **completely unauthenticated** (zero
   auth/Depends hits in main.py; test_connection, connection CRUD...). Publishing port 7860 to the enrich team
   exposes the whole dashboard, not just /v1. A reverse proxy that routes **only /v1/** is mandatory.

## 6. Git history & consumers

- `src/api/er_routes.py`: 2 commits — `a9aa693` (2026-11-24, routes + read-only role) and `b7b6164` (2026-11-24,
  wire fixes from HTTP round-trip test). `src/orchestrator/er_service.py`: 6 commits, `28aa361` (2026-11-24 core)
  → `25ceca0` (2026-11-26, type-ignore style only). **ER surface frozen since 2026-11-26** (~1 month); the month
  of later commits is bench/docs, zero ER churn.
- Contract docs landed `b8389db` (2026-11-24, "P21 rev. c — the v1.3 answer (D-61…D-70)"), markdownlint pass 2026-11-26.
- Review findings F1-F5 (.handoff/P21.review-feedback.md) all closed: F1 duckdb pinned `>=1.0.0,<2.0`
  (requirements.txt:26), F2 nightly report exists, F3 inject_enrichment_records live test exists
  (test_p21_live.py:178 G1), F4 mocked E-tier exists (test_p21_acceptance.py, 7 tests, in CI), F5 harness
  orphan-sweep at startup (p21_live_harness.py:40+).
- `.handoff` hits: P21.acceptance.md, P21.review-feedback.md, plus DECISION_whole_database_er_mode.md and
  forensics/audit traces mentioning er_routes. No client examples anywhere.
- **Consumers**: enrich team's client code is NOT in any scanned repo (§7). Their `er_service_openapi.json` never
  arrived — acceptance item 1 stays BLOCKED (contract-shape validation is against our own models only).

## 7. Other-repo quick scan

`grep -ril 'er_contract|/v1/entity-types|entities:resolve|ER_API_KEY|er_service_openapi'` over
standard, suggestion, ingestion, db-catalogue, normalization: **no real hits** — all matches were venv
site-packages noise; the single repo-file hit (`db-catalogue/tests/catalogue_fixes/attack3_a_c2.py:115`) is the
substring "read**er_contract**". The enrich client lives outside this machine's project set.

## 8. Bottom line — readiness by endpoint group

| Group | Verdict | Basis |
|---|---|---|
| Core unified-store API (health, entity-types, resolve, GET, PATCH, history) | **GREEN** (code/tests) | real impl, 18 live tests + 7 CI mocks, measured p95 284-298ms, CI green at tip |
| Extension-store group (PUT type, ext search/resolve/GET/PATCH, outbox+crash sweep) | **GREEN, conditional** | fully implemented & live-tested incl. crash injection — but needs `ER_ENRICHMENT_MONGO_URI` + reachable Mongo + write-capable Mongo user; zero production exposure so far |
| PATCH idempotency guarantee | **YELLOW** | contract behavior (replay same key) unimplemented; retried PATCH double-applies version/history |
| reviews/{ticket} | **RED (dead)** | no ticket producer; always 404. Fine for enrich (never gets tickets), misleading in surface — remove or wire |
| Deployment wrapper (config, TLS, gateway, health) | **RED for a server deploy** | destination creds empty + type:clickhouse in repo config; no TLS/proxy; container health ignores /v1; no runbook |
| Multi-tenant security | **RED** | single shared key, no per-client identity, unauthenticated dashboard shares the port |
| Performance at production scale | **YELLOW** | only test-scale numbers exist; full-table in-memory index per type is the known risk |

### Punch list to deploy TODAY (effort)

1. **[blocker, ~1h + creds]** Real server config: `destination: type postgresql` + host/user/pass/db via
   `${ENV}` placeholders in config.yaml (or a deploy-only config file); fill `.env` with `ER_API_KEY`,
   `ER_ENRICHMENT_MONGO_URI/DB`; point Mongo at `enrichment_entities` with a dedicated ER read-write user.
2. **[blocker, 2-4h]** Put nginx/caddy in front: TLS termination + route **only `/v1/*`** to :7860 (never expose
   the unauthenticated `/api/*` dashboard); drop CORS wildcard for /v1; hand the key to enrich over a secure
   channel and log client identity at the proxy (partial audit until per-client keys exist).
3. **[blocker or disclosure, 2-3h code / 0h doc-only]** PATCH Idempotency-Key: either wrap `patch_entity` in
   `idempotent_take` + read the header in the route (er_routes.py:191, er_service.py:1393), or send enrich a
   written deviation notice (retried PATCH double-bumps version/history — same set-values applied twice is
   mostly benign but breaks their replay assumption and v12 §4.6's `idempotent_replay:true`).
4. **[pre-deploy check, ~30min]** Run the live tier once against staging-equivalent DBs:
   `MERGE_ENGINE_LIVE_DB=1 pytest tests/part1/test_p21_live.py` (it is NOT in CI; CI only covers the mocked tier).
5. **[sizing, half-day]** Bench `prepare_batch`/`rebuild_index` against production-size destination tables (memory
   + p95); if the table is large, plan an index-refresh strategy before promising p95.
6. **[close external gap]** Ask enrich to send `er_service_openapi.json` (acceptance item 1 / C9) so response
   shapes get cross-validated, and get their explicit OK on the 64 KB item clamp.
7. **[hygiene, optional]** schedule `purge_er_idempotency(30)`, replace container HEALTHCHECK target (or add a
   keyless deep-readiness check), write a 1-page ER ops runbook (none exists today), decide fate of dead
   `GET /v1/reviews/{ticket}`.

### Owner decisions needed before deploy

1. **Credential model**: ship today with one shared LAN `ER_API_KEY` (contract D-51's "one internal client") and
   proxy-side logging, or gate deploy on per-client keys/gateway auth first?
2. **PATCH idempotency**: fix in code (2-3h) now, or declare the deviation to the enrich team in writing and fix
   post-deploy?
3. **Match-quality risk acceptance**: new/extension types resolve on **provisional** bars (no fitted `er_model`) —
   deploy with provisional thresholds now, or fit models on the real destination data first? (This directly drives
   MATCHED/AMBIGUOUS behavior enrich sees.)
