# Field-cardinality classification & write behavior — general design (D-6 compliant)

Task: auto-distinguish, per merged cluster field: (a) single-value conflict, (b) multi-valued
set (fan-out), (c) aggregation (union), (d) hierarchy (root+branch) — and write each correctly.
Grounded in run wf_c45822d1 (spool `logs/spool/wf_c45822d1.duckdb`, probed read-only below).
No mobin-specific baking anywhere: every rule is destination-structure inference or declared
per-destination config (D-10 shape, `.handoff/DECISION_whole_database_er_mode.md:220-222`).

## 0. Facts the design stands on (code, file:line)

- Survivorship collapses EVERY field to one value: `unify_entity_group.py:268-287`
  (`_resolve_conflict`), rules `:71-81`, field-class defaults `:101-120`, policy resolution
  `resolve_policy :132-159`; conflict record (all values + winner + rule) `:411-445`; losing
  values durable in `er_field_history` (`postgresql_destination.py:1574-1592`, written via
  `write_load_side_effects`, `nodes/load_data.py:1105-1131`).
- Child tables get ≤1 row per (cluster, child_table): `tools/load_data.py:745-767` (zip loop;
  deterministic id `:765` `deterministic_uuid("child_row", parent_id, child_table)`).
- Destination introspection TODAY: `get_table_schema` columns(name/type/nullable)+PK
  (`postgresql_destination.py:196-269`); `get_foreign_keys` col→ref-table
  (`:273-303`); `_fk_targets_for_column` multi-FK (`:305-...`); `get_entity_supertype_chain`
  (`:346-...`); `list_tables` (`:591`). **Absent:** UNIQUE constraints, column length limits,
  pg_enum (grep: zero — matches G-10 in `.handoff/DECISION_whole_database_er_mode.md`).
- Precedents to reuse: find-or-create dimension rows by deterministic content-hash id
  (`_materialise_dimensions`, `tools/load_data.py:462-566`, esp. `:540-544`); FK translation
  source-id→cluster-id with null-on-unresolvable (`_translate_foreign_keys :186-230`); real-PK
  upsert key (`_resolve_upsert_key :27-52`); per-destination contract reconciliation
  (`parse_request.py:42-51,55-81,219,317-344`); mapping entry carries
  `dest_table`/`dest_column`/`is_coalesced` (`map_fields.py:99,212-213,594-602`); gate rows carry
  per-row `action` map/skip (`human_nodes.py:553,604`, `_build_mapping_rows :521-660`);
  `conflict_policy` is a first-class run/profile key (`profiles.py:68`, `api/main.py:238-239`,
  `nodes/unify_entities.py:47`).
- Register confirms kinds 4/9/10 (row fan-out, multi-value junction, per-row discrimination)
  are ❌ today: `.handoff/MAPPING_LANGUAGE_REGISTER.md` rows 4, 9, 10.
- Owner positions: §22 matrix (`DECISION_whole_database_er_mode.md:270-287`), D-B/D-14
  hierarchy rule ratified (`:283-290`), F1 name guard
  (`.handoff/FIXER_patch_megacluster_transitive_merges.md`).
- Live spool numbers (this session, read-only duckdb probes): 3,941 company rows → 2,525
  unified (120 carry `_conflicts`); per-cluster distinct websites {2:19, 3:2, 4:3, 5:1, 17:1}
  (26 clusters ≥2); distinct foundingdate: 32 clusters ≥2; distinct entityname: 67 clusters ≥2;
  contact facts: 5,331 rows → 4,737 distinct (companyid, type, value); 822 company clusters with
  ≥2 distinct contact values (max 531 — megacluster); union-of-descriptions sizes top-3:
  8,724 / 7,890 / 6,155 chars (clusters f3543a83, a4dca53d, 157ab8a9).

## 1. CLASSIFIER

`classify(entity_field=(entity,src_field), dest=(table,col)) -> {single | multi | aggregate | hierarchy}`
using ONLY four signal families. No LLM in the classifier (determinism; the gate human is the
escape hatch).

### Signals

**S1 — destination structure (introspection; generic, runs for ANY destination):**
- `junction_set(dest_table, parent_table)` = `parent_table ∈ get_foreign_keys(dest_table).values()`
  AND dest_table's PK is surrogate or (parent_fk + value cols) AND **no UNIQUE constraint on any
  value column scoped to the parent FK** (new query `get_unique_constraints`; a UNIQUE
  (parent_fk, value_col) means "at most one satellite row per parent" ⇒ NOT a set home).
  FK + PK come from `get_table_schema`/`get_foreign_keys` today; UNIQUE is one new
  information_schema read (`table_constraints WHERE constraint_type='UNIQUE'`).
- `self_parent(dest_table)` = `get_foreign_keys(dest_table)` contains a col referencing
  dest_table itself → hierarchy-capable destination. Purely structural; mobin's
  `company.parent_company_id` (if FK-constrained) is detected with zero config. If it is NOT
  FK-constrained (mobin dump style, MAPPING_LANGUAGE_REGISTER "invisible to family widening"),
  hierarchy is only enabled via S3 — never by column-name guessing (D-6).
- `scalar_limit(dest_col)` = `character_maximum_length` from an extended `get_table_schema`
  (`postgresql_destination.py:234-240` add one column to the SELECT) — needed for aggregate caps.

**S2 — source shape (data, computed at extract/unify time):**
- `one_row_per_value`: the value arrives as its own extracted child entity carrying a parent-id
  column (proven in spool: `companycontact` rows carry `companyid`+`contacttype`+`contactstring`
  as separate rows). ⇒ fan-out happens at the child entity's own load, NOT via the parent's field.
- `list_in_column`: field value parses to a JSON array (or a single string that json.loads yields
  a list) — tested per field over ALL cluster member values; mixed scalar/array ⇒ multi with a
  data_quality note.
- `set_across_members`: N cluster members carry ≥2 DISTINCT normalized values for a field whose
  field-name class is NOT a declared identity/measure class (identity/measure = anything with a
  non-default survivorship from `_DEFAULT_FIELD_POLICIES` `:101-120` that is numeric_*/recency —
  e.g. foundingdate, revenue stay single no matter how many distinct values).

**S3 — declared per-destination profile (D-10 pack, section 4): explicit kind per
`table` / `table.column` / category. Highest precedence; the ONLY way to reach a destination
whose constraints are absent (mobin) or whose semantics contradict shape.**

**S4 — conservative DEFAULT: `single`** (today's survivorship; zero behavior change when nothing
fires), with UNAMBIGUOUS logging: every discarded non-winner under `single` already produces the
conflict record (`unify_entity_group.py:411-445`) and `er_field_history` row; section 3 turns
that into gate-visible counts.

### Decision procedure (deterministic, in order)

1. S3 explicit declaration ⇒ that kind (log source="profile").
2. `hierarchy`: `self_parent(dest_table)` (S1) OR profile `parent_link` (S3), AND at unify time
   the cluster passes the hierarchy predicate (§2.4). Orthogonal overlay: it can fire for the
   cluster even when individual fields classified `single`/`multi` (it splits the cluster, then
   the field classes apply within root and each branch).
3. `multi`: `junction_set(dest_target, entity_table)` (S1) AND (`one_row_per_value` OR
   `list_in_column` OR `set_across_members`) (S2). Junction without any set-shaped source signal
   still ⇒ multi (the destination says "N rows allowed"); a set-shaped source WITHOUT a junction
   home goes to 4.
4. `aggregate`: `set_across_members` (or `list_in_column`) AND dest target is a scalar TEXT
   column (S1: `type` text/jsonb, no junction home) AND field class is prose-like (longest-chain
   default `:114-116` — description/summary/*_notes). Log/limit columns without room are flagged.
5. else `single` (S4).

Anything where 3-5 disagree across the two halves (e.g. list_in_column into an INTEGER column)
⇒ `single` + data_quality flag "cardinality mismatch: N values, scalar home" — never silent.

### Where the classifier runs (justified by code)

- **Structural half at MAP time** (S1 + S3): `map_fields_impl` already resolves
  `(dest_table, dest_column)` per field (`map_fields.py:212-213,856-881`) and the mapping gate is
  the only human surface with a per-row action (`human_nodes.py:553,604`). Emit a `cardinality`
  tag on every mapping entry (parallel to `is_coalesced`, `_build_mapping_rows
  human_nodes.py:536-556`) so the reviewer sees/approves/edits "fan-out" before approval. Cache
  keyed by destination identity (`parse_request.py:42-51 _destination_identity` precedent).
- **Instantiation half at UNIFY time** (S2 + hierarchy predicate): only unify sees cluster
  membership (`nodes/unify_entities.py:95-162`). Pass the map-time class map into
  `unify_entity_group_impl` next to `conflict_policy` (`nodes/unify_entities.py:47,122-127`) as
  `field_cardinality`. Doing this at LOAD time is too late: post-unify, losing values survive
  only inside `_conflicts` for DISAGREEING fields (`unify_entity_group.py:413-415`,
  `tools/load_data.py:887-890` serializes them) — a clean per-field value set must be produced
  where the per-member records still exist.
- **LOAD time executes, never re-classifies** — keeps `load_data_impl` a pure executor inside the
  atomic transaction (`tools/load_data.py:604-607`), so a bad fan-out can never half-commit.

## 2. WRITE BEHAVIOR per class (touch-points)

### 2.1 single (default; = today + safety)
Unify: unchanged winner chain (`unify_entity_group.py:393-453`). Load: unchanged upsert.
Additions only in §3 (flag counts).

### 2.2 multi — child-row fan-out
- **Unify touch-point**: `unify_entity_group.py:393-409` — for class=multi fields, do NOT collapse:
  keep scalar winner in `unified[field]` (backward compat, idempotent re-runs, `_conflicts`
  untouched) and emit `unified["_multivalue"][field] = [{value, origin}, ...]` — all DISTINCT
  normalized values with provenance, sorted by (origin, value) for determinism.
- **Load touch-point**: `tools/load_data.py:_write_child_rows :745-767`. Replace the 1:1 zip:
  for a child_table classified junction_set, build one child row per distinct value-tuple of the
  parent cluster: `child_rec["id"] = deterministic_uuid("child_row", parent_id, child_table,
  normalized_value_hash)` (extends `:765`; today `(parent_id, child_table)` is the whole key —
  that single line IS the collapse). Same cluster ⇒ same ids ⇒ idempotent re-run preserved.
  Natural-key upsert: when `get_unique_constraints` shows UNIQUE(parent_fk, value_col), pass
  that as conflict target via `_resolve_upsert_key` (`:27-52` extended to return a tuple key);
  else surrogate id (safe: ids are content-derived).
- **Source-is-its-own-child-entity case** (company_contact in this run): no parent-field fan-out
  at all — child entity clusters ARE the distinct values; ensure dedupe per (parent cluster,
  normalized value) by routing child-record FKs through `_translate_foreign_keys` (`:186-230`)
  and upserting on the natural key so two child-clusters that normalize to the same value of the
  same parent collide into ONE row instead of two.
- **Normalization** (single registry, reused by fan-out dedupe and by ER): phone digits-only
  (+leading-0/98 Iran trunk forms folded), email lowercase, URL scheme/www/trailing-slash
  stripped. Wrong normalization = silent value duplication, so it is versioned config, not ad-hoc.

### 2.3 aggregate
- **Unify touch-point**: `unify_entity_group.py:403-409` branch: class=aggregate ⇒ value =
  dedup-by-whitespace-normalized-text, sort by (origin_priority DESC? NO — deterministic and
  origin-neutral: sort by (length DESC, value)), join with `"\n\n---\n\n"`; store segment→origin
  map in `unified["_aggregate_provenance"][field]` (provenance-preserving; already surfaced via
  `_source_ids`, `tools/load_data.py:911-921`).
- **Cap**: `min(scalar_limit(dest_col) from S1, profile fan_out/aggregate cap)`. Truncate at
  segment (whole-description) boundary, never mid-sentence; dropped segments go into the gate
  flag payload (they remain in `er_field_history` as the loss ledger). Today the LONGEST text
  wins untouched (`:114` longest rule) — aggregate can only add, so cap violations are flagged,
  not silent.

### 2.4 hierarchy (root + branches)
Detection (unify time, owner-ratified pattern `DECISION...md:283-290`, fully generic):
1. cluster members' normalized trade names agree — **hard F1 guard first**: enumeration-token
   disagreement (DISH corp vs "Dish Satellite TV"-style brand variants,
   `FIXER_patch_megacluster_transitive_merges.md`) ⇒ NO hierarchy split, stay as today;
2. registrable domains all equal or a strict brand-tree subset (same normalized-domain registry
   ER already uses);
3. location fields disagree across members (≥2 distinct normalized locations from the
   location-entity rows linked by translated companyid).
Output: cluster splits into root record (most-complete member = fewest NULLs, tie → origin
priority via `_apply_rule("priority")`) + one branch record per distinct location, each branch
record carrying `_parent_cluster_id = root cluster id` (new metadata key alongside `_cluster_id`,
`unify_entity_group.py:455-457`). Root/branch cluster ids =
`deterministic_uuid("branch", parent_cluster, location_norm)` — idempotent.
Write: load resolves `_parent_cluster_id` through the SAME cluster-lookup machinery as FKs
(`_translate_foreign_keys :186-230` with referenced_table = own table — the lookup already maps
source→cluster ids per table, `:219-229`) into the declared `parent_link.column`; branch rows
are additional parent rows, ids distinct from root, so the existing upsert handles them.
**Fallback (mandatory)**: destination without a self-parent link (neither S1 nor S3) ⇒ do NOT
split; keep one merged entity + emit data_quality flag "hierarchy candidate collapsed (no parent
link home)" with member/location counts. mobin WITHOUT an FK-constrained parent_company_id
therefore needs one profile line (S3), never code.
Branch home declared in profile (`branch_table` + discriminator, e.g. location-type column) —
absent ⇒ branches become plain child companies linked by parent id; locations always flow
through their own child table as today.

## 3. SAFETY — never silently drop (owner law)

Single artifact: a per-run **cardinality report** `{entity: {field: {class, signal,
values_in, values_written, dropped, fan_out_ratio, truncated}}}` produced at unify+load, spooled
next to `logs/spool/<run>.duckdb` (spool.py pattern), attached to the final-approval gate payload
(`human_nodes.py:661-708`, beside `pre_load_gate`, `nodes/load_data.py:571`).
Gate invariants added to `pre_load_gate`'s measure set (`_entity_measures`):
- `single`: `values_dropped_single` count (already exact from conflict records; now COUNTED and
  shown per field/entity, not only per conflict list) — any field with discard > tolerance
  (profile key, default: any) is listed RED-named at the gate.
- `multi`: fan-out ratio per entity = distinct value-facts / parent rows (wf_c45822d1 example:
  4,737/2,525 ≈ 1.9×) + per-parent max fan-out with an anomaly cap (spool shows 531 distinct
  contacts on one megacluster — the F3 anomaly-RED guard already refuses such clusters upstream,
  and a per-parent cap `fan_out_cap` (default 50) with gate-visible overflow count is the second
  net).
- `aggregate`: union size vs written size per field; every truncation named.
- `hierarchy`: roots, branch rows, links written, and every `hierarchy candidate collapsed`
  fallback named.
- classifier itself: one log line per (entity, field, class, winning-signal ∈ {profile,
  junction+source, junction, scalar+set, default-single}) — the gate shows the classification
  table so a human can re-classify any field before load (mapping-decision round-trip already
  exists, `human_nodes.py:649-657`).

## 4. MIGRATION — config keys & declarative profile (general; mobin = example only)

New top-level in `config/config.yaml` (peers `retry:`, `extraction:`) and in the run-profile
schema (`profiles.py:63-70 PINNED_KEYS += "destination_profile"`):

```yaml
destination_profiles:                 # list; matched by destination identity (db+schema)
  - match: {database: mobin, schema: v8}   # example ONLY — these values are data, not code
    field_cardinality:                # table or table.column -> kind (S3, highest precedence)
      company_contact: multi
      company_alias: multi
      relation_ship: multi
      company_classification: multi
      company.description: aggregate
    normalization: default            # phone/email/url registry version
    parent_link:                      # hierarchy enablement (S3 fallback path)
      table: company
      column: parent_company_id
      branch_home: {table: company_location, discriminator: location_type}  # enum 'branch'
    fan_out_cap: 50
    aggregate_cap: null               # null = destination column length, else this
```

Precedence: profile > structural-inference > default-single, pinned per run, gate-editable.
Code touch-points for migration: `_KNOWN_RULES`/`resolve_policy` gain no-op-safe rule names
`keep_all`/`union` (`unify_entity_group.py:71-81,132-159`) so an ad-hoc run can override one
field through the EXISTING `conflict_policy` surface (already API+profile-pinned,
`api/main.py:239`, `profiles.py:68`) without any new plumbing; connector gains three read-only
introspectors (`get_unique_constraints`, column `character_maximum_length` in
`get_table_schema`, `get_enum_values` — closes G-10/G-14 simultaneously,
`postgresql_destination.py:196-303` region). Nothing in src may contain the string "mobin",
"company_contact" or "parent_company_id" — enforced by a `scripts/lint_arch.py` rule alongside
the existing arch-lint baselines.

## 5. TEST PLAN — replay wf_c45822d1 spool READ-ONLY (numbers already measured this session)

Inputs: `logs/spool/wf_c45822d1.duckdb` tables `rows_company`, `rows_company_contact`,
`rows_company_location`, `clusters_company*`, `unified_company` (all `payload` JSON; join
`record_id`→`clusters_company.record_ids[]`). No live app (:7881) or DB touched.

1. **Phone/multi fan-out**: expect distinct (cluster, contacttype, normalized contactstring)
   facts = **4,737** (from 5,331 rows); clusters with ≥2 = **822**; assert classifier marks the
   contact field/table `multi` (junction via FK-to-company) and the replay's fan-out writer
   emits 4,737 distinct child keys (vs ≤2,525 today), ratio 1.9× reported; the 531-fact
   megacluster trips `fan_out_cap`+anomaly flag, not a crash.
2. **Website**: 26 clusters with ≥2 distinct (max 17) — two sub-cases asserted: junction home ⇒
   fan-out rows; scalar home ⇒ `aggregate`/`single` with N−1 named discards in the cardinality
   report (never silent).
3. **founded_date single**: 32 clusters ≥2 distinct values ⇒ class stays `single` despite
   multi-value source shape (field-class guard, §1 S2); winner = today's survivorship (120
   unified rows already carry `_conflicts`; diff must be zero vs current winners — regression
   pin).
4. **description aggregate**: top union sizes **8,724 / 7,890 / 6,155** chars
   (f3543a83 / a4dca53d / 157ab8a9): replay must show union ≥ today's longest-winner, segment
   integrity at cap, provenance map covers every segment, and no cluster loses text silently.
5. **DISH hierarchy**: C0 `708fa8ae*` (326 recs) / C1 `c1a801fd*` (265): assert (i) the two
   DISH clusters remain SEPARATE entities (F1/B2 — hierarchy must never re-merge them), (ii)
   within-cluster location disagreement (join `rows_company_location` by translated companyid)
   yields root+branch link counts > 0 for DISH-class retailer clusters in the mobin-profile
   replay, and (iii) ZERO split (fallback flag instead) in a no-profile replay of the same
   spool — proving the fallback, not the feature.
6. **Idempotence**: run the fan-out write twice over a sandbox sqlite/duckdb fixture; row counts
   and ids byte-identical second time (deterministic ids, §2.2).

## 6. Most important design decisions (chat summary mirrors this)
1. Class = map-time structural inference + unify-time source instantiation + load-time pure
   execution (three-phase, each grounded in where values are still reachable in code).
2. Destination UNIQUE/PK/FK structure (one new introspection query) is the PRIMARY multi-vs-
   satellite arbiter — generic, no per-destination baking; absence of constraints ⇒ never guess,
   fall to profile or single+flag.
3. Survivorship never deleted: `single` is the default class and keeps winner+history; multi/
   aggregate only ADD fields (`_multivalue`, `_aggregate_provenance`) — fully backward
   compatible, idempotent via extended deterministic_uuid.
4. Hierarchy is an overlay gated by F1 + registrable-domain + location-disagreement, with an
   explicit "no parent-link home ⇒ do not split, flag instead" fallback (D-B ratified, D-6 safe).
5. Everything lands on existing human surfaces: mapping-gate `cardinality` tag + new
   pre_load_gate invariants (discard counts, fan-out ratios, truncations) — the owner law
   "never silently drop" becomes measurable, gate-visible numbers.
6. Migration rides existing config surfaces only (`conflict_policy` keep_all/union rules;
   new `destination_profiles` declarative list pinned by profiles); mobin appears exclusively
   as YAML example data, with an arch-lint rule banning destination names in src.
