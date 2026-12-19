# FIXER patch — gate UX redesign (matches gate + final approval), owner verdict 2026-12-19: "very awful —
color, UI, structure, detail, explanation"
## Principles (owner laws)
1. Never make the operator click what a deterministic rule can decide (93.2% today via R1-R4).
2. Never show a number without its meaning: same word 'confidence' meant 3 different things this run
   (pair band score / cluster min-internal-edge / clamped fuzzy cap).
3. The machine's own safety verdict (pre_load_gate.would_fail, invariants) must be the FIRST thing on
   the gate, not a buried dict.
## Matches gate spec
- Funnel header (always): N records -> M clusters, merged-away, multi-clusters, pairs auto/excluded/
  band-shown/band-total (today: 339 shown of 70,542 — never said).
- ANOMALY TABLE first, red: clusters above size/linkage guard (G-16) with per-cluster evidence link
  (top names, domains, weakest edge, mechanism label from mech.json classification:
  domain-det / three-way-promotion / floor / model).
- SPLIT control per cluster (backend ALREADY supports cluster_decisions incl. merge_audit of splits —
  src/api/main.py:801, human_nodes.py apply_cluster_decisions; frontend never sends it). Bulk actions:
  'evict members by rule' from adjudication sheet format.
- Pending pairs: sort by mechanism + companyid/domain proof, group by decision class
  (auto-separate / auto-merge-candidate / needs-human), ONE checkbox per group, per-pair evidence panel
  showing model vs floor vs llm components (fixes 'high confidence says different???' forever).
- Colors: red = engine says WRONG (anomaly/veto/discarded), yellow = uncertain, green = machine-confirmed.
## Final approval gate spec
- Lead with pre_load_gate: would_fail + per-invariant table (which entity, why, evidence link).
- WITHHELD DOMAINS table mandatory at top: entities the loader will NOT write, per-entity row counts,
  reason (no destination table / alias unmatched / contract refusal), % of data withheld. Today 59%
  withheld was a dict buried under exemptions.
- Reconciliation ledger per entity: extracted -> clusters -> unified -> rows-to-write (multi-value
  fan-out counts once cardinality lands) + conflicts count with drill-down to er_field_history rows.
- Quality report severity must not render 'completed/green' while gx_checks_skipped=true.
## Acceptance (replay today's payload)
Re-render wf_c45822d1 final payload: withheld 7 entities x 24,525 rows visible without scrolling;
would_fail=True in red at top; company 326-member cluster in anomaly table; 339 pairs collapsed to
3 decision groups.
