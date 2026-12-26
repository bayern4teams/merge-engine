# DBIG (db-catalogue) capability audit — ER-service dependence test

Repo: /home/bayern/Projects/db-catalogue, tip `30a750a` ("Merge branch 'feat/open-api-docs' into main").
Mode: strictly read-only; no writes, no execution of their services, no git mutation. No empirical
probe was needed (all claims are code-grep + doc-grounded; "NOT FOUND" claims follow exhaustive grep).
Decision question (per skill step 1): DBIG would replace *our* hand-written schema introspection +
FK/relationship inference on a unified Postgres DB that they operate collectors for. Consuming gate:
merge-engine ER service (contract `docs/er_contract_v13`). Binding principle **D-7**: their output is
leads/evidence explicitly marked as guesses; our engine verifies against live data; we never convert
their `tentative`/`AMBIGUOUS` into our assertion.

Services: collectors :8441, catalog-builder :8442, requester :8443, planner :8444, contracts :8445
(docs/API.md:11-241; all bearer-key-gated except `/healthz`, `/docs`, `/redoc`, `/openapi.json` —
docs/API.md:5-7).

---

## 1. Exposed surface (verified against code, matches docs/API.md)

| Capability we need | Route | New computation or read-through |
|---|---|---|
| Register a DB/connection | **No API route.** A DB is registered by their operator editing `deploy/sources.toml` + a login JSON in `deploy/secrets/sources/` (deploy/config/sources.example.toml:1-27; docs/DEPLOY.md:98-102). Adding a DB = file edit + container recreate (docs/DEPLOY.md:331). | n/a — operator action |
| Trigger a scan/collect | `POST /v1/scan-requests` (requester, api.py:124) — requester HMAC-signs and forwards to collector (`adapter:"http"`), or bundle-drop adapter. Gate: caller scope `scan`, source/namespace allowlist, capability allowlist, `expires_at` (requester/scan.py:80-88 → `UNAUTHORIZED_SCOPE`/`UNAUTHORIZED_CAPABILITY`/`EXPIRED_REQUEST`). Deploy default allows only `capabilities=["metadata"]` (deploy/config/requester.toml `[requester.scan]`). | New computation (full re-read of scopes) |
| Scan status | `GET /v1/scan-requests/{id}` (requester api.py:135) and `GET /v1/collector/scan-requests/{id}` (collectors api.py:33) → `ScanReceipt` (schemas/ir-v1/scan-receipt.schema.json; `bundle_path` is a **shared-volume path**, not downloadable). | read-through |
| Fetch a snapshot | **No route.** Bundles/snapshots live on a shared volume; requester explicitly refuses signed snapshots and reads `snapshot_dir` from disk (requester/search.py:53-63; deploy/config/requester.toml `snapshot_dir`). Builder swaps `snapshots/current` symlink (builder/api.py:87-95). Assembly job status returns a job record, not content (builder/api.py:72-77). | — |
| Query schema (tables/columns) | `GET|POST /v1/catalogue/search` (api.py:72,106) — FTS5 over **entries only** (objects+fields; index schema `entries` table, search.py:237-241). Returns name, kind, data_type, object_id, namespace, description, tags, capabilities, per-entry `evidence_status` set, observed_at; response carries `snapshot_digest` + `completeness` (search.py:521-530). | read-through of indexed snapshot |
| Query relationships | Only two ways: (a) `POST /v1/catalogue/questions` returns `relationships` — full machine-readable edge bodies but **bounded to ≤20 edges touching retrieved entries** (answer.py:309-317; config default `relationship_limit=20`, requester/config.py:35); (b) `POST /v1/join-paths` pair-by-pair. **No route enumerates edges of a source.** | read-through, bounded |
| Refresh | Re-scan (new id/idempotency_key) → poll collector → `POST /v1/builder/assemblies` with **all** finished scan ids → `POST /v1/catalogue/reindex` → `POST /v1/planner/graph` (docs/DEPLOY.md:236-262; requester api.py:142-149; planner api.py:56-67). Full replacement, no incremental merge; search refuses `STALE_INDEX` until reindex (search.py:418-426). | new work, manual 5-step pipeline |

## 2. ir-v1: what describes tables/columns/relationships; are guesses marked?

- Records: `object` (kind table/view/collection + tags/attributes), `field` (data_type, ordinal,
  nullable, tags), `constraint` (primary/unique/foreign/index with `target_object_id` +
  `target_field_ordinals`), `edge`, `evidence`, `profile`, `value_tokens`, `value_ranges`
  (schemas/ir-v1/*.schema.json).
- **Relationships are explicitly marked as proposals**: `Edge.status` ∈
  declared|strong|tentative|rejected|observed (contracts/models.py:131); `REFERENCE_CANDIDATE`
  edges are always created with `status="tentative"` and `confidence=None`
  (builder/builder.py:1035,1046; composite edges builder.py:360). `Edge.evidence_tier` ∈
  verified|plausible|unverified_cross_source (models.py:140; tier chosen at builder.py:1027-1033,
  `_unproven_tier` builder.py:370-373). The renderer prints `confidence` as "not calibrated" when
  None (builder/render.py:271-273). Nothing ever sets a numeric confidence. Owner decisions flip an
  edge to tier `verified` or status `rejected` (builder.py:1063-1068). The candidate engine itself
  is name/type/uniqueness/overlap based with DEC-traceable refusal rules (builder.py:788-956) —
  genuine, deterministic, evidence-cited **guess generation**.
- LLM review exists but is capped: model output lands as `kind="model_suggestion"` evidence,
  "never changes declared facts" (builder/reviewer.py:1,273-280).
- **Entity-table / name-column detection: NOT FOUND.** Exhaustive grep across `packages/*/src`,
  `schemas/`, docs: no table-role, entity-table, semantic-column or name-column-detection feature.
  Only hits are unrelated: `entity` as a local variable naming graph nodes (planner/paths.py:75-78),
  `"role": "path_only"` a row-kind marker in question context (search.py:689), FK-candidate name
  scoring (builder.py:832,846 — column-pair guesses, not table roles), and prose in research docs.
  Their model carries no table-role concept; this capability does not exist, computed or exposed.
- Schema-drift caveat: builder writes `field_pairs` and `numeric_ranges_overlap` onto edges
  (builder.py:1047) — carried because `Record` is `extra="allow"` (models.py:17) and consumed by
  the index (`edge.model_dump().get("field_pairs")`, search.py:313-317) — but these fields are
  **absent from schemas/ir-v1/edge.schema.json**. Also `evidence_status` filter docs say
  "(`proposed`, `confirmed`, ...)" (search.py:178) while no such `Edge.status` values exist —
  filter against declared/tentative/observed/rejected instead.

## 3. Auth model / DB credentials

- Every route (except docs/health) needs a per-caller bearer key with a scope
  (search/ask/reindex/scan on requester api.py:18-23; `assemble` builder; `plan`/`graph` planner;
  owner decision 16, docs/API.md:5). Caller keys file `DBIG_CALLER_KEYS_FILE`
  (deploy/config/requester.toml).
- Scan requests are additionally HMAC-SHA-256 signed by the requester (schemas/ir-v1/
  signed-scan-request.schema.json; requester/scan.py:88+); the collector must know the requester's
  key and token with `scan` scope (scan.py:66-73). `requester_id` must be in the source's
  `authorized_requesters` (sources.example.toml `[defaults]`).
- **The DB credentials are theirs, not ours**: one read-only account per source
  (`dbig_reader`; ClickHouse `readonly = 2`), login JSON per source owned by uid 10001
  (docs/DEPLOY.md:100-102; sources.example.toml headers; docs/THREAT_MODEL.md:37 — read-only
  identity, separable metadata/profiling grants). DB hosts must resolve to private/LAN addresses
  (contracts/security.py `private_host_refusal`); plain HTTP on LAN is their current deployment
  (ADR-001, `DBIG_ALLOW_PLAIN_LAN`). Consequence: to serve our unified DB we ask them to add a
  source (operator file edit); we never hand them credentials with write or beyond-catalog read.

## 4. Freshness / incremental

- No incremental scan: each ScanRequest re-reads its whole scopes; a snapshot is assembled from
  the named bundle set (docs/API.md:73) and atomically replaces `current` (builder/api.py:87-95).
  Updating one source requires reassembling with the current bundles of the others — caller-side
  bookkeeping, no "latest bundle per source" endpoint.
- Versioning: manifest `as_of` + `completeness` + per-file digests (schemas/ir-v1/manifest.schema.json);
  every search/join-path/plans response is pinned to `snapshot_digest` (search.py:521-530;
  planner/paths.py:176); `STALE_INDEX`/`STALE_PATH` refusals (search.py:42,418-426; plans.py:238-244).
  Freshness knob: `max_age_seconds` per entry vs `observed_at` (search.py:496-499).
  Gap: `manifest.as_of` is not returned by any route — search gives digest+completeness only.
- The five-step refresh sequence (scan→poll→assemble→reindex→graph) is documented for a human
  operator (docs/DEPLOY.md:233-262); no single refresh endpoint.

## 5. Caveats: sampling / never-read-values / engines

- Default = metadata only: `allowed_capabilities = ["metadata"]` in their own deploy
  (deploy/config/requester.toml); scan-request docs say "`metadata` is all v1 deployments serve"
  (schemas/ir-v1/scan-request.schema.json). No row is read by default.
- **What IS available without reading values**: Postgres planner statistics — per-field
  `null_frac`, `n_distinct` (→ `Profile.uniqueness`, `distinct_estimate`), `avg_width`,
  `row_count_estimate` via `pg_stats`, deliberately excluding `most_common_vals`/histograms
  because those contain real values (collectors/runtime.py:255-303; Profile.method
  `source_statistic`, models.py:155-157). So measured-uniqueness + name + type + FK-declarations
  are all available metadata-only. **That is exactly the substrate a name-column proposal could
  be built on without ever reading values** — but they do not expose such a label (see §2 NOT FOUND).
- `sample` capability is opt-in, keys values as HMAC tokens (`value_token_key_env`,
  runtime.py:208) with the sample method recorded honestly as biased `first_rows_limit:N`
  (runtime.py:201-204,244); raw values never enter catalog records (models.py:149 "No raw value
  ever appears here").
- Engines: `postgresql`, `clickhouse`, `mongodb` all implemented (source.schema.json enum;
  runtime.py `discover_clickhouse`:1065, `_probe_mongo`:1477, `_mongo_paths`:1536). Our unified
  Postgres DB is their most complete path (pg_stats profiles, pg_catalog FK discovery,
  runtime.py:889 "one read-only transaction and no user table reads").

## 6. Join paths (planner) — read-through for cross-table ER joins

- `POST /v1/join-paths` {from_id,to_id,max_hops,max_paths} (planner/api.py:42). Graph "references"
  = DECLARES_FK + REFERENCE_CANDIDATE (graph.py:103-110) + observed JOINS (graph.py:256-263);
  `rejected` excluded, `unverified_cross_source` guesses excluded unless operator flag
  (paths.py:100-110, planner/config `include_unverified_cross_source` default False — requester
  mirror requester/config.py:42).
- Response per path (paths.py:162-186): `path_id`, ordered `object_ids`, `edge_ids`,
  `evidence_ids`, aggregate `status` (**"tentative" if any hop is a guess** — never silently
  promoted), `snapshot_digest`, merged `limitations`, warning
  `CROSS_SOURCE_CANDIDATES_UNVERIFIED`. Same-source paths win over roundabout cross-source ones
  (paths.py:195+, DEC-4) — good for a single unified DB.
- `POST /v1/plans` renders a read-only AST-checked SELECT for a join path (plans.py:235-265);
  "the plan is never run by the planner" (docs/API.md:234).

---

## Verdict per capability slice

| Slice | Verdict | Basis |
|---|---|---|
| 1. Trigger schema+relationship scan of our unified DB | **genuinely-central** | Only component that registers sources and reads pg_catalog/FK/profiles as evidence-cited records (§1,§3); we must not reimplement collector + candidate engine |
| 2. Bulk machine-readable mapping proposals (edges incl. tentative, column pairs, tiers) | **depends-for-narrow-slice, blocked on gap** | Computed and indexed, but only exposed bounded (≤20, question-scoped) or pair-by-pair (§1,§2) → ask A1 |
| 3. Entity-table / name-column proposals | **do-not-depend (absent today)** — request as optional lead | NOT FOUND after exhaustive grep (§2); we compute this ourselves from their exposed object/field/profile/edge data (D-7: our guess, our verification) → ask A5, decline-safe |
| 4. Refresh / re-scan | **depends-for-narrow-slice** | Works; full replacement, manual 5-call pipeline, no per-source refresh, `as_of` not in any response (§4) → asks A2, A4 |
| 5. Join paths for cross-table ER joins | **genuinely-central (read-through)** | /v1/join-paths + /v1/plans, guesses honestly aggregated as tentative (§6); zero new asks, use as-is |
| 6. Value sampling / profiles | **depends-for-narrow-slice** | metadata-only pg_stats uniqueness/nullability is usable evidence; `sample` opt-in and biased-first-rows (§5) → question A6 |

**Biggest gap vs our three needs:** need (1) is met (multi-call), need (3) is met (manual), but
need (2) — machine-readable *bulk* proposed mapping — is only half-exposed: the full edge corpus
with column pairs and guess-markers exists in every snapshot and in their index, yet no route
returns it except as a ≤20-row window around a natural-language question. And the entity/name-column
layer does not exist at all.

## Corrections / notes for our decision doc
- No prior decision of ours asserted table-role features that this audit disproves; if the earlier
  "they have table roles"-style phantoms appear in our docs, retract per skill rule (grep evidence:
  none, tip 30a750a).
- Doc drift to report (cheap ask A3): ir-v1 edge schema missing `field_pairs`/`numeric_ranges_overlap`;
  search docs' `proposed`/`confirmed` example statuses don't exist in `Edge.status`.
