# ER Service — Operations Runbook (B7)

Scope: deploying and operating the `/v1` Entity Resolution service
(`src/api/er_routes.py` + `src/orchestrator/er_*.py`) on the shared
`template` box. Contract: `docs/er_contract_v13.md`. Related decisions:
D-11 (ER-owned side tables), D-49 (load-pause), D-51 (single client key,
superseded per-registration by B3), D-62 (Mongo isolation), D-67 (item clamp).

Conventions: env **names** only in this doc and in every tracked file;
secret **values** are written `[REDACTED]`. Placeholders that must be
measured at deploy time are marked `MEASURED PENDING` — never fill them
from a guess.

---

## 1. Deploy target facts

| Item | Value |
| :--- | :--- |
| Host | `develop@10.10.9.42` |
| Box | `template` |
| CPU | 12 cores |
| RAM | ~14 GiB free |
| Root disk | 9.8G total, ~6.4G FREE |

Consequences of the disk number (non-negotiable):

| Rule | Why |
| :--- | :--- |
| Slim **multi-stage** Docker image is mandatory | ≤6.4G free; a single-stage image with toolchains does not fit |
| No build cache retained (`docker builder prune` after each build; `--no-cache` when rebuilding) | build layers are the fastest way to fill 6.4G |
| Final image size must be **MEASURED and documented** at deploy (`docker image inspect <img> --format '{{.Size}}'`) | capacity promise, not vibes |

| Measurement | Value |
| :--- | :--- |
| Final image size (uncompressed) | MEASURED 2026-12-28 (dev-box build, `docker image inspect -f '{{.Size}}'`): **199,176,090 bytes (~190 MiB)** — multi-stage slim, no toolchain in final layers |
| Final image size (compressed, as pulled) | MEASURED 2026-12-28 (`docker save \| gzip -1`): **198,048,396 bytes** |
| Container RSS under target load | MEASURED 2026-12-30 ON 10.10.9.42 (`er-service-api-1`, `docker stats` cgroup samples while driving 250 sequential `entities:resolve` calls, 0 failures): **idle 213.0 MiB → under-load min 213.4 / max 214.5 MiB, last 214.5** (n=6 samples, 1.5 s spacing) — flat profile, consistent with the B8 sandbox proxy (202.7 → 203.0 MB over 200 ops, `tests/part1/b8_staging_measured.json`). Throughput same box: 800 resolves total, 0 failures, ~60 ms/op wall sequential |
| Destination scale limit | MEASURED 2026-12-30 (`tests/eval/er1m_staging_last.json`, isolated bench instance): at a **1,000,000-row destination**, resolve/search costs **38–63 s/op** (warm == cold; per-query candidate scoring is the cost, not the rebuild), API pinned at the 2 GiB limit, Postgres idle; planted-variant recall@10 5/10; look-alike exposure 0/10 — degradation is fail-safe (AMBIGUOUS, never false merges). **1M-row destinations are UNSUPPORTED until the incremental-index / frequency-capped blocking fix (FIX-60-class) ships**; small-store floors above are the supported regime |
| Disk headroom after `docker image prune -f` | MEASURED 2026-12-30 ON 10.10.9.42 after deploy+prune: `/home` (where docker data-root + containerd now live post 12-30 reorg) **231G total, 8.6G used, 213G free (4%)**. The old ≤6.4G root-FS constraint is retired — the box cutover moved docker storage to the 231G volume; containerd root is `/home/docker-data/containerd` |
| Image boot smoke (dev-box, 2026-12-28) | container boots, uvicorn binds 0.0.0.0:7860 (`MERGE_ENGINE_HOST=0.0.0.0` in `Dockerfile.er` — a container's own loopback is NOT reachable through published ports); `/v1/health`: missing key → 401, wrong key → 401. **Correction (2026-12-30):** the "valid key → 500" observed in the bare smoke was NOT correct fail-closed behavior — the real defect was that no production entry point ever called `initialize_server()`, so `build_service()` raised "MCP server not initialized" even WITH a destination configured. Fixed at the entry point (`src/main.py` seeds the global config for both modes; pinned by `tests/unit/test_main_entry.py`). Images ≥ `v0.1.1` carry the fix; a correctly booted container answers valid-key `/v1/health` with 200. |

Co-tenants already on the box: **DBIG stack, normalization,
search-assistant**. Do not assume spare capacity beyond the numbers above.

### 1.1 DEPLOYED 2026-12-30 (owner-approved plan) — live record

| Item | Value |
| :--- | :--- |
| Project home | `/srv/stacks/er-service/deploy/` (house convention post box-reorg; `compose.yaml` + `.env` 600 + `config/platform_overrides.yaml`) |
| Services | `er-service-api-1` (image `ghcr.io/bayern4teams/merge-engine/er:v0.1.1`), `er-service-postgres-1` (`postgres:16-alpine`), `er-service-mongo-1` (`mongo:7`) — named volumes, restart `unless-stopped` |
| Bind | `10.10.9.42:7860` LAN (owner-ratified interim; §7 proxy+TLS+allow-list still the upgrade path) |
| Release images | `v0.1.0` = B7 measured build, pushed to ghcr, digest `sha256:aaf41398…`. `v0.1.1` = v0.1.0 + the entry-point fix (`src/main.py`, commit `2df68dd`) layered via `docker cp`+`docker commit` because Docker Hub was TLS-blocked for a full base rebuild at deploy time; the in-image `main.py` sha256 verified equal to the repo file. **Proper rebuild due once registry egress works.** |
| Config overlay | destination → service postgres (`er_served`, schema `public`); `rerank_mode: auto_merge_only` + `rerank_auto_merge: 0.77` (c458 gate green on the gateway arm — precision 1.0 / recall 0.2 @0.77, `tests/eval/wave_c_gateway_2026-12-28.json`); `rerank_auto_split` UNSET and `ann_blocking_enabled: false` stay off (never gate-measured / ungated placeholder) |
| Ledger placement (owner ruling) | served client schema carries ONLY client data (`public.companies`, `public.merge_engine_entity_map`); all 11 ER ledger tables live in the separate `merge_engine` schema (connector `er_schema` default) |
| First served registration | `first-served-db` → own er-postgres, `schema=public`, `er_schema=merge_engine`; conformance `ok=true` at registration; per-registration key returned once at activation, stored `deploy/first-registration-key` (mode 600) |
| E2E proof (all live, 2026-12-30) | no-key `/v1/health` → 401; keyed → 200 `{"status":"ok"}`; `resolve` → `CREATED`; re-ask of same company (fresh idempotency key) → `MATCHED` same id; `entities:search` finds it; `GET` 200 + ETag; `PATCH {"set":…}` with `Idempotency-Key` → 200; `…/history` shows the patched field. Load: 800 resolves, 0 failures, ~60 ms/op |
| Secrets | `ER_API_KEY`/`ER_DB_PASSWORD`/`ER_MONGO_PASSWORD` generated on-box (`openssl rand`); `GATEWAY_API_KEY` = the same gateway key the merge-engine uses, piped via stdin; no value ever in chat/log/commit |


Hard rule: **no host mutation beyond the container.** No apt packages, no
systemd units, no host-level nginx/ports reconfiguration, no edits to
co-tenant stacks. Everything the ER service needs lives inside its own
container + reverse proxy container + bind-mounted config.

---

## 2. Deployment recipe

The repo-root `Dockerfile` builds dashboard SPA + `/v1` in one process
(port 7860). For this deploy only `/v1/*` is published (§7), so the image
below drops the Node stage; if the dashboard must ship too, use the repo
3-stage Dockerfile unchanged and keep it behind the proxy.

### 2.1 Multi-stage slim Dockerfile sketch

```dockerfile
# stage 1 — python deps only (no npm, no gcc left behind)
FROM python:3.11-slim AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev
COPY requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# stage 2 — runtime: libs + code, nothing else
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/* && apt-get clean
COPY --from=deps /install /usr/local
COPY pyproject.toml ./
COPY config/config.yaml config/config.yaml
COPY src/ src/
RUN groupadd -r eruser && useradd -r -g eruser -d /app -s /sbin/nologin eruser \
    && chown -R eruser:eruser /app
USER eruser
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS -H "X-API-Key: ${ER_API_KEY}" \
        http://127.0.0.1:7860/v1/health || exit 1
CMD ["python", "-m", "src.main", "--mode", "gradio", "--port", "7860"]
```

Build hygiene on a 6.4G disk: `docker build --no-cache ... && docker builder
prune -f && docker image prune -f`, then record the size in §1's table.

### 2.2 Compose snippet (config mounted read-only)

Secrets are files/env injected at deploy time (`[REDACTED]` values live
only in the host-side `.env`, never in git or the image). The deploy-only
config file (destination `type: postgresql` + `${VAR}` placeholders per
the `.handoff/er_service/status.md` punch list item 1) is mounted
**read-only** so the container can never rewrite it:

```yaml
services:
  er:
    image: merge-engine-er:<pinned-tag-or-digest>
    read_only: true
    tmpfs: [/tmp]
    ports:
      - "127.0.0.1:7860:7860"   # loopback only — §7 proxy is the only door
    env_file:
      - /opt/er-service/.env    # host path, 0600, never committed
    environment:
      ER_API_KEY_FILE: /run/secrets/er_api_key
    volumes:
      - /opt/er-service/config.yaml:/app/config/config.yaml:ro
    secrets:
      - er_api_key
    healthcheck:
      test: ["CMD-SHELL",
             "curl -fsS -H \"X-API-Key: ${ER_API_KEY}\" \
              http://127.0.0.1:7860/v1/health || exit 1"]
      interval: 30s
      timeout: 5s
      start_period: 30s
      retries: 3
    restart: unless-stopped
```

Health check target is `GET /v1/health` **with the `X-API-Key` header**
(`X-API-Key: <ER_API_KEY>` — placeholder token, substituted from the
secret at deploy). The route fail-closes with 503 when `ER_API_KEY` is
unset (`er_routes.py:99-103`), so a misconfigured deploy fails the health
gate instead of serving unauthenticated writes. Note the stock image's
HEALTHCHECK curls `/` (the SPA root), which does **not** test ER
readiness — this snippet replaces it. `/v1/health` is shallow (key check
only, no DB/Mongo probe); DB reachability is proven by the first real
request or the registration flow (§3).

`ER_ENRICHMENT_MONGO_URI` / `ER_ENRICHMENT_MONGO_DB` (default
`enrichment_entities`): unset ⇒ service runs **without** extension-type
capability; extension ops answer 503 `EXTENSION_STORE_DOWN` +
Retry-After 30, unified traffic unaffected (D-62).

---

## 3. Registration flow (B3 — one service, many handed-over DBs)

Registrations let enrich hand over *their* unified DBs to this one service.
Registry table `er_registration` lives in the **central** service schema
(D-11); each served DB gets its own ledger side tables at verification
time. Selector: optional **`X-Registration`** header on the normal v13
routes — accept `registration_id` or `name`; absent ⇒ the config-driven
default destination (byte-identical pre-B3 behavior). The endpoint list
stays the contract's nine; nothing is added to it.

| Step | What happens | Failure behavior |
| :--- | :--- | :--- |
| 1. Register | Validate name (`^[a-z0-9][a-z0-9_-]{0,63}$`), client_kind, `connection_env` — **env-var NAMES only**, values expand at connect time and never enter a table/log/commit | 422 shape errors; 409 duplicate name; 503 `REGISTRATION_ENV_MISSING` (listed names unset); 500 `REGISTRATION_INCOMPLETE` (needs host/user/database) |
| 2. Live verification | a) **connect** to the served DB; b) **conformance floor** — expected unified-type tables present, `er_*` ledger tables never flagged (B4 replaces this with the full report, shape stable); c) **ledger bootstrap** — `ensure_er_side_tables()` runs *inside the served DB* (D-11) | any connect/auth/DDL/conformance failure: loud typed report stored in `conformance`, registration left **disabled**, `health=down`, **no key issued** — there is no half-live registration |
| 3. Activation | verification ok ⇒ `enabled=true`, key digest stored (SHA-256), **clear key returned exactly once** in the response — the single time it ever exists in clear | — |

Key handling:

| Fact | Consequence |
| :--- | :--- |
| Key returned exactly once (activation) | lose it ⇒ rotate; nothing in the DB can re-reveal it (only the digest is stored) |
| Rotation **is revocation** | `rotate_key` swaps the digest; the old key dies on the next request, **no grace window** — treat rotation as the emergency-off tool |
| Keys are per-registration | cross-tenant reads/writes impossible by construction; audit trail per key |

Enable/disable (`set_enabled`): flips the row's `enabled` flag immediately
and takes effect on the next request — a disabled registration authenticates
as unknown even with a valid key. Use disable (not rotation) for planned
maintenance, rotation for suspected compromise; disable + rotate together
for a full cut-off.

### 3.1 The admin surface (B6 — same contract on all three doors)

The registration lifecycle above is driven through ONE shared validator
(`src/orchestrator/er_admin_contract.py`); REST, MCP and the UI panel are
three doors onto the same body shape, the same rejections, and the same
success payloads (law O-4 — a body that fails on one door fails
identically on the others):

| Door | Calls |
| :--- | :--- |
| REST | `POST /v1/registrations` · `GET /v1/registrations[/{id-or-name}]` · `POST /v1/registrations/{id}/enable\|disable\|rotate-key\|limits` · `POST /v1/registrations/conformance-test` |
| MCP tools | `er_register_db` · `er_list_dbs` · `er_db_admin` (enable/disable/rotate_key/set_limits) · `er_conformance_test` |
| UI | Settings → “ER service databases” panel (`src/ui/frontend/src/components/ErRegistrationsCard.tsx`; TS types mirror the contract field-for-field) |

Guard law: admin runs on the **global key only** — a request carrying
`X-Registration` on an admin route is refused (`400 ADMIN_GLOBAL_ONLY`),
so a per-DB key can never create, disable, rotate, or enumerate peers.
`conformance-test` is a dry probe: it answers the same verdict the
activation gate computes, without storing or enabling anything — use it
from the UI panel *before* register when a partner sends connection names.
Key secrecy: `api_key_sha256` never leaves any response; the clear key
appears only in register/rotate responses (the UI shows it once, in the
session, and keeps nothing).

---

## 4. Limits tuning (B5 — per-registration, adaptable by ruling 3b)

Every number is read from the registration's `limits` record
(`set_limits`; values above `DEFAULT_LIMITS`, never hardcoded in the
rebuild code). Unregistered/global traffic behaves as before: rate and
concurrency **off**, 64 KB clamp live.

| Knob | Default | `None` means | Tuning note |
| :--- | :--- | :--- | :--- |
| `rate_rps` | `None` (off) | no rate limit (contract §8 baseline) | token bucket, burst = 1s of tokens — matches the client's Retry-After retry loop |
| `concurrency` | `None` (off) | no in-flight cap | semaphore with **no wait**: saturated answers 429 at once; never make it queue in-process (would pin the worker thread) |
| `max_item_bytes` | `65536` (64 KB, ratified) | — (must be a positive int; 422 otherwise) | per-item size clamp, D-67 — enrich was told the ceiling and must accept it |
| `timeout_s` | `10` | — (falls back to 10 if unset) | per-request deadline → 504-shaped answer |
| `max_index_rows` | `None` (no guard) | no refusal threshold | memory guard for the per-batch full-table index rebuild; ships with the **measured** value from the B5 curve — MEASURED PENDING, fill at benchmark |

What the shaped answers mean (client contract — honor `Retry-After`, resend):

| Answer | Cause | Client action |
| :--- | :--- | :--- |
| `429` + `Retry-After` | rate bucket empty **or** concurrency slots all taken | wait the header seconds, resend identical request (idempotency keys make resend safe) |
| `504`-shaped timeout | request exceeded `timeout_s` (default 10 s) | resend; if repeated, the batch is too big or `prepare_batch` is paying its O(table) read — check index size, not just the number |
| `413`-shaped size rejection / `truncated:true` | item above `max_item_bytes` (default 65536) | split the item's payload (`extra` overflow) or raise the clamp via `set_limits`; today the clamp truncates with `truncated:true` rather than erroring |

---

## 5. D-49 load-pause behavior

During a batch merge **load**, the service pauses writes; reads keep
serving.

| Surface | During load | Header |
| :--- | :--- | :--- |
| `POST /v1/entities:resolve` | `503` `{"error": "LOAD_RUNNING"}` — the **whole request** is rejected (v1.3 §5.4), never per-item | `Retry-After: 30` |
| `PATCH /v1/entities/...` | `503 LOAD_RUNNING` (same pause discipline, advisory locks + in-process gate) | `Retry-After: 30` |
| `GET /v1/entities/...`, `/history`, `/entity-types`, `POST /v1/entities:search` | **stay up** — reads/search are not paused | — |

Client duty (already contractual): wait for `Retry-After`, resend the
whole batch with the **same** idempotency keys. Operator duty: nothing —
the pause is automatic at load start/end; do not "fix" a LOAD_RUNNING by
restarting the container.

---

## 6. Ledger side tables — backup / restore

The ER-owned schema (`merge_engine` by default, D-11) holds all state the
service can lose and must not:

| Table | Contents | Loss impact |
| :--- | :--- | :--- |
| `er_idempotency` | replay ledger (resolve + PATCH keys) | retried requests re-apply |
| `er_review` | review tickets | dead surface, cheap to lose |
| `er_field_history` | every field change incl. rejected attempts (v1.3 §5.7) | audit trail gone |
| `er_entity_version` | change feed consumers read | enrich id-sync breaks |
| `er_redirect` | merge redirects ("ids never stop working") | stale ids stop resolving |
| `er_model` | fitted matching models | types fall back to provisional thresholds (D-63) |
| `er_type_registry` | registered extension types | extension types vanish from catalog |
| `er_enrichment_record` | extension-store ledger mirror | extension ledger-first breaks |
| `er_registration` | B3 registry (digests, env names, limits) | every registration gone (keys are unrecoverable even in backup — only digests exist) |

(`er_split`, `er_extension_outbox`, `entity_map` are bootstrapped in the
same schema and ride along automatically.)

With registrations, each **served** DB has its own copy of the ledger
side tables (D-11); back up each served DB's ER schema with the same
command against that DB.

Backup (run as the writer/app role or a role with schema read):

```bash
pg_dump -h <host> -p <port> -U <app_role> -d <database> \
        -n merge_engine -Fc -f er_ledger_$(date +%F).dump
```

`-n merge_engine` suffices — all ledger/registry tables live in that one
schema. Restore into an empty/new DB with `pg_restore -d <database>`; the
service re-runs idempotent DDL (`ensure_er_side_tables()`) at startup, so
restore + restart converges.

Idempotency purge (rows older than N days; nothing schedules it — put it
on cron alongside the backup):

```sql
SELECT purge_er_idempotency(days => 30);
```

---

## 7. Security

### 7.1 Secrets policy

| Secret | Delivery | Never |
| :--- | :--- | :--- |
| `GATEWAY_API_KEY` (proxy-side key the gateway injects as `X-API-Key`) | env/secret at the proxy container | baked in image, committed, logged |
| `ER_API_KEY` (service global key; per-registration keys live as SHA-256 digests in `er_registration`) | env/secret, host `.env` 0600 | baked in image, committed, in a doc (this file writes `<ER_API_KEY>`) |
| `ER_TEST_PG_*` (live-tier DB creds, `MERGE_ENGINE_LIVE_DB=1` runs) | CI secret / local shell | baked in image, committed, used in production |

Registration `connection_env` stores env **names** only; any value found
in a table, log line, or commit is an incident. Rotate immediately
(rotation revokes instantly, §3).

### 7.2 Reverse proxy — expose ONLY `/v1/*`

The app process also serves `/api/*` dashboard routes that are
**unauthenticated** and CORS `*` (dev-convenience). Publishing :7860 raw
would hand the whole dashboard to clients. The proxy must route only
`/v1/*` and must never forward `/api/*`.

nginx sample (same discipline in caddy: `handle /v1/*` + deny everything
else):

```nginx
upstream er_backend { server 127.0.0.1:7860; }   # container is loopback-bound

# enrich hosts allowed to reach /v1 (edit: real client CIDRs)
geo $er_client {
    default        0;
    10.10.9.0/24   1;   # MEASURED PENDING — fill with the enrich CIDR(s)
}

server {
    listen 443 ssl;
    server_name er.internal.example;             # fill at deploy
    ssl_certificate     /etc/er/tls/fullchain.pem;   # [REDACTED] material
    ssl_certificate_key /etc/er/tls/privkey.pem;     # [REDACTED] material

    # belt-and-braces: /api/* and everything else is blocked outright
    location / {
        return 404;
    }
    location /api/ {
        return 404;
    }

    location /v1/ {
        if ($er_client = 0) { return 403; }      # source-IP allowlist, enrich hosts only
        # gateway owns auth: inject the service key, strip whatever client sent
        proxy_set_header X-API-Key "<ER_API_KEY>";  # from env/secret mount, not this file
        proxy_set_header X-Registration $http_x_registration;
        access_log /var/log/nginx/er_access.log main;  # client identity per request
        proxy_pass http://er_backend;
    }
}
```

Notes: TLS terminates here only (the app is plain HTTP :7860). The
`X-Registration` header passes through untouched so per-registration auth
still applies inside. Proxy access log is the interim audit trail until
per-client gateway identities exist. Drop the CORS wildcard for proxied
`/v1` responses if clients are non-browser (curl/SDK) — no need to
advertise `*`.

### 7.3 DB roles

- `docs/er_readonly_role.sql` provides the **read-only** role
  (`er_readonly`) over the data schema and the ER side tables — hand that
  to dashboards, the review panel, debugging, and the enrich team's read
  paths. Never hand out the app credentials for reads.
- The **writer** role is needed **only by the service process** (it writes
  idempotency rows, ledger, history, side-table DDL). Nothing else — not
  the proxy, not dashboards, not CI except the live tier — gets it.

---

## 8. Quick checks after any deploy

| Check | Command | Pass |
| :--- | :--- | :--- |
| Image size recorded | `docker image inspect <img> -f '{{.Size}}'` → §1 table | number filled, not invented |
| Disk headroom | `df -h /` on 10.10.9.42 | ≥ MEASURED PENDING baseline kept for co-tenants |
| Health via proxy | `curl -fsS -H "X-API-Key: <ER_API_KEY>" https://<proxy>/v1/health` | `{"status":"ok"}` |
| Dashboard stays dark | `curl -s -o /dev/null -w '%{http_code}' https://<proxy>/api/` | `404` |
| Non-allowlisted host | from an off-list IP: same `/v1/health` curl | `403` |
| Live tier pre-deploy (staging DBs) | `MERGE_ENGINE_LIVE_DB=1 pytest tests/part1/test_p21_live.py` (`ER_TEST_PG_*` set) | green; it never runs in CI |
| Purge cron installed | host crontab / systemd timer calling `purge_er_idempotency(days=30)` | scheduled (nothing schedules it otherwise) |
