# Model-free boundaries — what deterministic code decides, and models may never decide

Status: LAW (embeddings wave S5, 2026-12-21). Vendored from
`.handoff/arch_emb/plan.md` §S5 and extended with the S2/S3/S4 stage laws, per the
round-3 dispatch. Any change to a row here is an owner decision, not a model, a
threshold, or a merge. Line citations are as of the round-3 wave branch
`fix/embeddings-wave-2026-12`; doc-rot CI keeps them from pointing past EOF.

## The boundary table

Nothing in the right column may be delegated to an embedding, a reranker, or the
LLM. Models PROPOSE (candidate pairs, band order, shortlists in a gate payload);
deterministic code DISPOSES.

| Never a model | Where (verified 2026-12-21) |
| --- | --- |
| Pair laws R1/R2/R3/B1 — scope, name+domain, payload identity (FIX-58 territory) | `src/mcp_server/tools/entity_adjudication.py:714` (`decide_pair`), imported `src/mcp_server/tools/resolve_entities.py:41-53`, called :692/:719 |
| Contract-wins rename + identity targeting (strict law: exact / whole-word alias-set only — FIX-58 F2 shipped round 4; recall keeps `resolve_dest_table`) | `src/orchestrator/utils/entity_aliases.py:241` (`resolve_dest_table_identity`), `src/orchestrator/nodes/parse_request.py:352` (`_strict_resolve`), gate re-audit :426 (FIX-58 F3) |
| Destination contract scope law (provisioned tables are never candidates; FIX-58 F1 class-inheritance guard in law-2) | `src/mcp_server/tools/dest_family.py:145` (`provisioned_tables`) |
| Scope-modes wire contract (FIX-57 A2): an explicit `merge_target` is honored by CODE — the LLM proposes, the contract decides, never a silent re-widen; ONE validator serves UI/REST/MCP (ruling O-4) | `src/orchestrator/scope_modes.py:92` (`validate_merge_target_payload`), `src/orchestrator/workflow_service.py:189` (`start_from_body` — same service behind REST `start` and MCP `start_merge`) |
| Table→entity grouping ("no LLM involved" header invariant) | `src/orchestrator/utils/entity_grouping.py:105` (`_table_key`), :135 (`group_tables_into_entities`) |
| Dependency-tree keying (byte-identical-tree acceptance) | `src/orchestrator/nodes/analyze_dependencies.py` (tree keys at the module's entry section) |
| Fellegi-Sunter EM fit, token blocking/purge/meta-blocking, CEP | `src/mcp_server/tools/resolve_entities.py:2395` (`_fit_match_model`), :1945 (`_generate_candidate_pairs`) |
| Splink default engine promotion | `tests/unit/test_splink_default_invariant.py` + measured-gate pattern `tests/eval/last_gate.json` |
| Cluster repair/split laws | `src/orchestrator/nodes/human_nodes.py:360` (`pending_invalidated_by_splits`), mega-cluster transitive-merge patches |
| Survivorship chain + field history (class-first composition, UUIDv7 total order) | `src/orchestrator/er_hooks.py` (`er_field_history` emit, :267 region); §3.13 protocol in `.handoff/emb_research/report.md` |
| Field-taxonomy class assignment (class 4 = evidence AGAINST match) | measured features only — never a name list, never a model label |
| Negative assertions (§3.8, not yet built) | replay-on-every-run code, not a model judgment |
| Embedding-as-primary-scorer | BANNED by measurement: §2.7 of `.handoff/emb_research/report.md` (scalar similarity cannot express "Model X1 vs X2") and the p22 bake-off arm-B precision 0.814 vs the 0.933 floor. FS stays the scorer. |

## Stage laws added by this wave (S2/S3/S4)

These narrow the proposal surface further; each is test-pinned on this branch.

1. **ANN is retrieval-only.** `embedding_candidate_pairs`
   (`src/mcp_server/tools/resolve_entities.py:1865`) unions candidate pairs beside
   the trigram pass. An ANN pair carries no score into clustering — FS scores every
   pair exactly as before. Pinned by `tests/eval/test_ann_retrieval_tier.py`.
2. **The reranker cannot outvote a law verdict.** Pairs carrying an affirmative
   NON-merge `decide_pair` verdict (human/proposal) are collected uncapped as
   `law_adverse_pairs` in the scoring pass; `_prefilter_band_with_reranker`
   (`src/mcp_server/tools/resolve_entities.py:4212`) may ORDER them but never
   promote or demote them. A 0.99 model score cannot merge a NEEDS-HUMAN pair
   (Techstars P159 is the receipt). Pinned by `tests/eval/test_rerank_tier.py`.
3. **Deciding rerank modes require a gate-measured threshold.**
   `rerank_auto_merge`/`rerank_auto_split` ship UNSET; `auto_merge_only` and
   `auto_decide` REFUSE to run (loudly) while the threshold they need is unset —
   thresholds come from `scripts/rerank_c458_gate.py` on the 339 owner verdict
   pairs, never from a guess (D-53 posture).
4. **Every model decision carries its receipt.** Evidence entries stamped
   `method: "rerank"` record model pin + rounded score + threshold; scores round
   to `evidence_decimals` BEFORE any comparison (served drift ±0.0014).
5. **Field-mapping shortlists are gate-payload proposals only.**
   `src/mcp_server/tools/field_shortlists.py` is consumed by
   `scripts/p22_field_mapping_bakeoff.py` and nothing else; `map_fields` imports
   neither it nor any client. Auto-accept requires the hybrid arm ≥ 0.933 on the
   vended p22 truth AND owner ratification. Pinned by
   `tests/unit/test_field_shortlists.py` (import-surface assertions).
6. **Model outages never decide anything.** Every stage above fails OPEN to
   review (loud skip, heuristic ordering kept, nothing auto-excluded) — the
   existing LLM-failure shape. A silent degraded mode is a defect, not a feature.
7. **Named closure is a graph fact.** When a route exists but the chosen
   winner doesn't carry the rows, the union across ALL verified routes runs
   and reports (`scoped_union_report`, `cross_origin_unreached`) — absence is
   only ever allowed loudly, never silently (FIX-57 A2 G-a/G-c).

## Cross-references

- Proposal/benchmark plan: `.handoff/arch_emb/plan.md` (S1–S6, effort/risk table).
- Measurement history: `.handoff/emb_research/report.md` (§2.7 scorer ban, §2.19,
  §2.22 serving pins, §6 not-recommended list).
- Round-3 gate ledger (live vs deferred, cost numbers, owner questions):
  `.handoff/FIX_ROUND.md` §ROUND 3.
- Identity path (OFF-LIMITS this wave): `.handoff/fix58_forensic/report.md`.
