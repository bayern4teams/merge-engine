# p22 google_v1 ground truth (vendored 2026-12-21)

The P22 field-mapping bake-off truth for benchmark `google_v1` — 3 SQLite
sources (core / finance / CRM) around a Google target, 60 entity records,
entity types company/staff/contact/product. Vendored because the only copy
lived in ephemeral scratch (`git clean` / disk churn risk); Round 3 dispatch
S0 ordered this as the first commit.

## Provenance

- Source (this machine): `.tmp/benchmark_runs/google_v1/20261210-1903_657117b_fpgoogle_full_DRAFT/bench/`
- `truth/` and `truth_delta/` verified **byte-identical** (`diff -rq`) across
  all 10 recorded runs (20261125-1424 … 20261210-1903) on 2026-12-21; the
  newest run directory was used as the copy source.
- `benchmark.yaml` carries the custody fields verbatim:
  `approved_truth_sha256: 9aa87b66fdba88b6ef3854fa0099757f17705f384fa6a4360447942463a7d5a1`,
  `approved_by: agent:claude-opus-5-5`, `approved_at: 2026-10-25T14:26:01+00:00`,
  with the owner's recorded self-review decision
  (“owner, 2026-10-25: review google_v1 yourself”).
- Truth is DERIVED by the bench tooling's `build/derive_truth.py` from the
  original `ground_truth/` labels — `truth/**` must never be hand-edited.
- Integrity: `SHA256SUMS.txt` covers every vendored file; verify with
  `sha256sum -c SHA256SUMS.txt` from this directory.

## What is included

- `truth/` — base-truth labels: `mapping.csv` (the P22 field truth — 133
  expected source→dest column mappings over 10 columns:
  entity_type,origin,table,source_column,expected,reason,alternatives,
  coalesce_rank,confidence,evidence), `golden/{company,contact,product,staff}.csv`, `records.csv`,
  `entities.csv`, `expected_counts.csv`, `hard_pairs.csv`, `conflicts.csv`,
  `schema/{tables,columns,foreign_keys}.csv`, `steps/*` (per-stage expected
  artifacts).
- `truth_delta/` — the same shape for the `delta` variant (incremental run).
- `benchmark.yaml` — benchmark definition incl. origins, variants, approval.

## What is NOT included

Run outputs (`results/`, logs, checkpoints, `spool/`, `quality.json`) and the
`mem_*.csv` memory files — those are per-run artifacts, not ground truth.
They remain in `.tmp/benchmark_runs/google_v1/` while that scratch lives.

## Consumers

- S4 of the embeddings wave restores the p22 bake-off harness under
  `tests/eval/` on this truth (harness `p22_bakeoff.py` was confirmed absent
  from repo and `.tmp`; see `.handoff/emb_research/report.md` §3 row 3).
- Gate rule (D-53 precedent): no auto-accept default for any embedding/rerank
  field-mapping arm until the hybrid arm measures precision ≥ 0.933 on this
  truth.

S4 addition (2026-12-21): destination/ddl.sql vendored too — the p22
bake-off harness (scripts/p22_field_mapping_bakeoff.py) needs the
destination column vocabulary and truth references it; SHA256SUMS.txt
regenerated after this file landed. The sqlite sources under raw_data/
remain deliberately NOT vendored (bench workspace owns them; harness
takes --benchmark-root).
