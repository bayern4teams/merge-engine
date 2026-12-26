# Message to the DBIG team (owner forwards)

Subject: ER-service integration with DBIG — five precise asks, mostly read-throughs of what you already compute

We are wiring our entity-resolution (ER) service (merge-engine, contract `er_contract_v13`) onto a
unified Postgres database that your stack will catalogue. Our integration shape is: register that
DB as a DBIG source, trigger a metadata scan, then read your catalogue over HTTP to seed ER — which
tables look like the entity table, which columns are id/name/domain-ish, and how tables join. One
binding principle governs everything below, so expectations stay honest: **your outputs are leads
and evidence, marked exactly as you mark them (`tentative`, `evidence_tier`, "not calibrated"), and
our engine verifies every one against live data before acting on it; we never convert your
`tentative`/unverified items into our assertions.** We are asking you to expose and slightly extend
what you already compute — not to make decisions for us.

## Asks (ordered by cost to you)

1. **Read-through endpoint for stored relationships** — `GET /v1/catalogue/relationships`
   (scope `search`), paginated, filters `source_id`/`source_ids`, `status`, `evidence_tier`,
   `kind` (default: `DECLARES_FK` + `REFERENCE_CANDIDATE` + `JOINS_OBSERVED`, never `rejected`),
   returning each edge from the `relationships` table **verbatim** as your question route already
   builds it (`search.py` relationships body): `id, kind, status, evidence_tier, from, to,
   from_source, from_namespace, to_source, to_namespace, columns[[child,parent], …], evidence
   (explanation sentence), and containment metrics (basis, estimate, lower, upper) when present`,
   plus the response-level `snapshot_digest`/`completeness` you already attach to search.
   *Why:* every consumer seeding a mapping needs the full edge corpus machine-readably; today it is
   reachable only as a ≤20-edge window around a natural-language question (`relationship_limit=20`)
   or pair-by-pair join-path calls. This is pure read-through of an already-indexed table — zero new
   computation.

2. **Freshness fields in existing responses** — include `manifest.as_of` (already required in
   `manifest.schema.json`) in the `GET/POST /v1/catalogue/search` response body next to
   `snapshot_digest`/`completeness`, and in `GET /v1/scan-requests/{id}` receipts the
   `observed_at`/scope the completed scan covers.
   *Why:* every ER refresh cycle must answer "how old is what I just read?" with one call; today the
   digest is opaque and `as_of` is only inside the volume-side manifest.

3. **Contract drift, field-level** — (a) add `field_pairs` and `numeric_ranges_overlap` to
   `schemas/ir-v1/edge.schema.json` (the builder emits them via `extra="allow"` and your own index
   reads `field_pairs`); (b) fix the `evidence_status` filter docs in `/v1/catalogue/search` — the
   examples `(proposed, confirmed, …)` are not members of `Edge.status`
   (`declared|strong|tentative|rejected|observed`).
   *Why:* we parse snapshot edges and API docs mechanically; undeclared fields and phantom enum
   values are silent integration bugs, and fixing them is a schema/docs-only change.

4. **One-call refresh for a registered source (if cheap; otherwise skip)** —
   `POST /v1/catalogue/refresh` {source_id, scopes} that internally runs the documented sequence
   (scan → poll → assemble with the latest bundle of every other source → reindex → planner-graph)
   and returns a job id pollable like `/v1/builder/assemblies/{job_id}`. If orchestration inside one
   service is against your design, the zero-cost alternative we accept: publish the exact minimal
   call sequence with concrete payload defaults (the DEPLOY.md steps 1–9, in machine-usable form)
   and a rule for naming the current bundle of each source, so we can run the pipeline ourselves.
   *Why:* schema drift is continuous; a 5-endpoint manual pipeline with hand-managed bundle ids is
   the thing most likely to make our catalogue silently stale.

5. **Optional, clearly-marked proposals only: table/column role candidates** — a small derived
   label set over records you already hold, exposed as its own endpoint or as fields on search
   entries, for example `{object_id, proposal: candidate_entity_table, name_column: <field_id>,
   basis: [declared_pk | uniqueness_measured | name_words | fk_degree], status: "tentative",
   confidence: null}` — built strictly from metadata you already collect (names, `data_type`,
   `constraint` records, pg_stats-based `Profile.uniqueness`/`null_fraction`, FK graph), never from
   reading values, computed with the same honesty rules as `REFERENCE_CANDIDATE` (always
   `status="tentative"`, evidence cites the rule that fired, `confidence` stays `null`).
   *Why:* "which table is the entity table, which column is the name column" is the one layer ER
   needs that neither your catalogue nor raw schema gives today; you have the best signals for it,
   and as a *lead* it saves us re-deriving it — while **we compute it ourselves too**, so a "no" is
   a perfectly acceptable answer and changes nothing else in this list.

## What we deliberately do NOT ask (checked, not wanted)

- **No values, ever.** Not raw sampled values, not `value_tokens`, not `value_ranges`, not
  `most_common_vals`. Our ER reads values itself, under its own grants; your metadata-only default
  (`capabilities: ["metadata"]`) is exactly the surface we want, and we will not ask you to enable
  `sample` for our sake.
- **No calibrated confidence.** Keep `Edge.confidence = null` ("not calibrated"). An uncalibrated
  float is worse for us than your `status`+`evidence_tier`+evidence sentence, which we consume as-is.
- **No promotion of `model_suggestion` evidence into facts**, and no request that the LLM reviewer
  change edge status — its weak-evidence role is correct.
- **No execution on our side of your stack's output-as-command**: we will not ask you to run join
  SQL or feed plans to anything; we use `POST /v1/plans` output as a hint we re-check (we know the
  planner never runs plans, and we don't want it to).
- **No lineage/observations features** (`/v1/lineage/paths`, JOBS) — irrelevant to ER; please don't
  scope-creep for us.
- **No change to your snapshot/artifact delivery model for us**: we do not want the signed-bundle/
  shared-volume path as our integration; we want the HTTP read-throughs above instead.
- **No new credential handling by us**: our unified DB gets a DBIG-owned read-only role
  (`dbig_reader`-equivalent) as per your deployment rules; we won't ask you to accept a
  connection string from an API call.

## Acceptance bar (what "done" means for each accepted ask)

- **A1**: one authenticated `GET` (scope `search`) returns, for our `source_id`, every
  non-`rejected` `DECLARES_FK`/`REFERENCE_CANDIDATE`/`JOINS_OBSERVED` edge in the current snapshot,
  with the field list above identical in shape to the question route's `relationships` entries;
  method: we diff the endpoint's output against the `relationships` table row count for that source
  (or a documented count in the response); scope: single unified Postgres source, all its
  namespaces; freshness: results always from the snapshot whose `snapshot_digest` the response
  carries, `STALE_INDEX` semantics as today.
- **A2**: `as_of` present and equal to the manifest's value we can read in the volume-side manifest
  of the same digest.
- **A4** (if taken): a single call leaves search+graph answering from the new snapshot within one
  poll interval, and every intermediate failure is a typed code we can branch on (no silent partial
  refresh; `completeness: partial` visible in responses if any step degraded).
- **A5** (if taken): every proposal row carries `status: "tentative"` and a `basis` naming the rule;
  no row without evidence; the endpoint returns zero rows rather than guessing when signals are
  absent.
- **Our commitment, stated so you can hold us to it:** we will never post-process your
  `tentative`/`unverified_cross_source`/AMBIGUOUS-marked items into our own asserted mappings — our
  gates only "upgrade" a lead after verifying it against live data under our own read-only grant,
  and anything unverifiable stays surfaced as a lead in our outputs too. If our checks contradict a
  lead, we report the contradiction back to you as evidence rather than quietly diverging.
