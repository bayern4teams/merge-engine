# FIXER PATCH DRAFT #2 — make dependency ordering ALGORITHM-FIRST for constraint-free sources (2026-12-19, verified root causes)

Context: real-user runs showed dependency trees falling to an UNVERIFIED all-roots fallback whenever the congested shared LLM host timed out. Verified diagnosis (agent + assistant byte-checks): the app ALREADY intends algorithm-first (frugalGPT cascade comment `analyze_dependencies.py:106-110`; `_join_graph_to_dependency_tree` returns fully-covered trees with **0 LLM calls**, :178-207) but three verified defects defeat it on constraint-free sources:

1. **Fallback throws away real evidence.** `_matrix_to_dependency_tree` (:592-605) consumes only matrix entries (0 on diffbot); the JoinGraph is used ONLY negatively (`_graph_refutes_heuristic_edge`, :609-643) — the 7 confirmed `companyid->company.companyid (100% overlap)` INDs (app_ui.log:4115-4146) never become tree edges; result: all-roots (learnings #14) with evidence "one stack frame up".
   Fix: seed fallback tree from `tree_from_graph` already computed at :178 (pass as `base=` to both call sites :300, :380); keep the UNVERIFIED warning only for heuristic-derived additions.
2. **Mutual-tier cancellation drops BOTH directions** of equal-tier pairs (~:839-851) and discards coverage -> forces the LLM even with decidable direction.
   Fix: directional tie-break via child-side NON-uniqueness (reuse `_ColumnProfile.unique/is_unique`, join_graph.py:443-448): keep the edge whose child column repeats; delete both only when uniqueness also tied.
3. **DataError-killed probes (issue #5 family).** `_verify_inclusion` passes raw typed values (`filter_values=list(child.raw)`, join_graph.py:512) — datetime->text probes die server-side, silently losing candidate evidence (likely hides `location->company`, `company_technographic->company`).
   Fix: str()-normalize values at the probe boundary (:508-514) or skip type-incompatible pairs explicitly; either way stop returning None silently.

Acceptance: on the diffbot fixture, a run with the LLM DISABLED must produce a dependency tree containing the 7 proven IND edges (>=7 of ~11 ground-truth edges, roots={company,person}); UNVERIFIED fallback must never contain fewer edges than `tree_from_graph`. Add unit tests pinning each fix. ~40 LOC, no new probe machinery.
