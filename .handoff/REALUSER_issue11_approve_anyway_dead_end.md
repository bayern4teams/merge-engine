# Issue #11 — final-approval gate lets you approve a run its own payload says would fail; the guardrail
# failure that follows is terminal (hit live 2026-12-19, wf_c45822d1)
Sequence proven by logs+status:
1. human_final_approval payload contained pre_load_gate.would_fail=True (mapping_coverage, largest_
   cluster_share, flagged_clusters, null_identity_share) — the machine KNEW.
2. The gate still accepted approve (owner approved via CLI after issue #10 hid the UI):
   load_data ENTER 15:37:00 -> guardrail ERROR 15:37:06 'refusing to load: largest_cluster_share =
   0.135 (threshold 0.0157; violating: company); flagged_clusters = 118 (threshold 0.5; violating:
   company, company_employee_category, company_location, company_technographic, relation_ship_type)'
   -> 15:37:13 'Node load_data failed unrecoverably' -> workflow status=failed.
3. No error gate, no retry-after-fix, no threshold-override surface -> wasted approve + dead end.

GOOD NEWS recorded: the guardrail protected v8_diffbot completely (nothing written; verified by the
guard running before any INSERT). G-16-style safety EXISTS and worked.

Fix direction (fixer): (a) final-approval gate must REFUSE approve when would_fail=True and render the
violating invariants inline (red, per-entity, with evidence links); (b) offer explicit repair path —
threshold override requires typed ack + is recorded to run report, or route the operator to split/edit
controls (backend already supports cluster_decisions); (c) guardrail failure must land on a recoverable
error gate (retry load / adjust-and-retry), not unrecoverable death — all state (spool, unified,
checkpoints) already survives, so a retry costs seconds; (d) with issue #10 fixed, the operator sees
would_fail BEFORE approving.
Acceptance: replay today's payload -> approve button disabled with reasons; override path loads with
recorded ack; guardrail trip now offers retry.
