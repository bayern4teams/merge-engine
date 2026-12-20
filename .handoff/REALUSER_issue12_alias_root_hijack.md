# Issue #12 — Destination-contract alias can hijack source-root entity names at the dependency gate

Found: 2026-12-20, run `wf_757fb7c8` (owner-driven rerun on the merged tip `03d25b7`), caught live at `human_review_deps` by the owner. Aborted by owner before approval — no downstream cost.

## Evidence (mechanical, checkpoint store + live schemas)
- Source (live, schema `diffbot`): 13 tables; roots `company` (3,941 rows) and `person`. **No alias tables exist in the source.**
- Destination in that run: schema `v8_diffbot` recreated as the 44-table v8 PRODUCT schema (includes `company_alias`, `person_alias`, `company_classification`, `event`, `news`, `contract`, `product`, `data_quality_issue`, `merge_engine_entity_map`, partitions, views).
- Dependency tree produced: roots were `company_alias []` / `person_alias []`; **`company` and `person` absent entirely**; 12 true edges inflated to ~24 with fabricated parents (`company_contact -> [company_alias, company_industry]`, `relation_ship_type -> [company_alias, company_industry, company_location]` — industry/location are companyid-containment SIBLINGS, not FK parents).
- Comparison run `wf_c45822d1` (12-table destination): correct roots `company []`, `person []`, minimal true edges, `company_experience -> [company, person]`, `company_investor -> [investment_round, company]`. Scored 9/10 vs 3/10.
- Gate note contradicted the tree: table_selection_notes said "request explicitly names companies and persons" while the tree contained no company/person node.

## Mechanism (hypothesis, high confidence — forensic owed)
`analyze_dependencies.py:25` now consults `entity_aliases.ALIAS_GROUPS / concept_matches` (single-vocabulary consolidation from the 2026-12 wave). With a WIDER destination contract, a sibling destination table (`company_alias`) concept-matches the source root harder than the source root's own canonical name; the dependency LLM then keys the tree by that display name, and the true root disappears. Sibling-containment edges from the value-verified join graph were additionally accepted as "parents".

## Laws violated (pre-existing, general — not diffbot-specific)
- G-9 (destination rename discipline): entity identity comes from the SOURCE; destination names are mapping targets/display only, never identity.
- Dependency tree must be keyed by the source-table/entity identity the extraction layer will actually use.

## Required fix (fixer round 3; ledger FIX-58)
1. Dependency tree keys = canonical SOURCE entities; a destination table may never rename or replace a source-root node. Machine-checked assertion, not a prompt nicety.
2. Parent edges only from real dependency evidence (FK / inclusion-dependency where child key ⊂ parent key and the child row is unconstructible without the parent row). Sibling co-containment (both ⊂ company) is NOT a parent edge — keep it in the join graph for closure, exclude from extraction ordering.
3. Gate self-consistency check: every entity named in `table_selection_notes`/targets must exist as a tree node; loud RED row otherwise (never silent).
4. Acceptance: fixture with destination contract containing a `<root>_alias`-style sibling — tree roots stay the source roots; fabricated sibling edges absent; old 12-table fixture stays byte-identical.

## Owner context
Owner deliberately re-runs against the correct 12-table mirror for this validation phase; the 44-table product contract is a FUTURE test worth doing after this fix (it already paid for itself once by exposing this bug).

## AMENDED 2026-12-20 15:13 — bug is ALWAYS-ON + NON-DETERMINISTIC (run wf_d917f2c7)
Owner re-ran; destination was still the same product contract (32 base tables — mirror not restored). Hijack repeated (roots company_alias/person_alias, company/person absent). NEW finding: tree node names DIFFERED between the two runs on byte-identical inputs —
- 14:55: company_technographic / company_financial / company_investor / company_employee_category
- 15:13: technographics / finance / investor / employee_category (company_investor node absent entirely)
=> dependency-tree identity is LLM-whim non-deterministic on a wide destination contract, not merely alias-hijacked. Edge count was right this time (12), roots still wrong. Fix 1 must therefore produce DETERMINISTIC source-canonical keys independent of LLM output and destination contract breadth. Replay/profile/ledger keying assumes stable entity identity — this violates it at the gate.

## CORRECTION 2026-12-20 15:30 — trigger claim retracted; regression is ENGINE-SIDE only
Earlier hypothesis ("wide destination contract is the trigger") is FALSE and retracted: REALUSER_RUN_PLAN.md §3 proves the destination was ALWAYS a mobin_schema_v8 structure-clone (the current 32-base-table schema IS the original contract; no 12-table mirror ever existed — "restore the mirror" advice void). The 2026-12-19 run produced the CORRECT tree (company/person roots) against this SAME contract. Between them: the merged fixer waves.
Suspect range (mechanical): wave commits touching entity naming — primary 466d470 (FIX-19 entity_aliases: new alias-group entries incl. company_classification, NEW resolve_dest_table()/subject_prefixed() consulted by the dependency/parse path). Non-determinism between the two 2026-12-20 runs on identical inputs means the tree naming additionally depends on LLM output whose schema-context changed with the vocabulary.
FIX-58 acceptance hardened: dependency-tree entity keys must be deterministic functions of the SOURCE schema only (two runs, same inputs => byte-identical dependency_tree), destination-contract-invariant, source-roots never replaceable.

## ROOT CAUSE PROVEN 2026-12-20 15:45 — deterministic, reproduced 6/6 offline (.handoff/fix58_forensic/report.md)
My "non-deterministic" amendment (15:13) is PARTLY RETRACTED: LLM replays are byte-identical (3/3 per thread); the two afternoon runs had DIFFERENT user_request text (owner reworded), and the alias hijack itself is 100% DETERMINISTIC. Naming drift across runs = unvalidated display names over different request texts, not sampling noise.
TRUE call chain (no LLM needed to reproduce): FIX-28 law-2 (wave 466d470, dest_family.provisioned_tables) misfires on the mobin-v8 CLASS-TABLE-INHERITANCE pattern — company/person/contract/product all have `id PK` that is also `FK → entity`, so law-2 ("single-col PK that is itself an FK ⇒ item-provisioned fact") STRIPS the true roots from the destination contract (live introspection: provisioned = {company, contract, entity, entity_history, person, product}). Then FIX-19's contract-wins rename (parse_request.py:346-382, widened form at :356-359) exact-misses `company`, and concept_matches' compound-token fallback (entity_aliases.py:225-226) token-matches `company_alias` → root renamed. analyze_dependencies keys the tree on the renamed targets. Pre-wave: `company` was in the contract → exact match won → correct tree.
Secondary vector: map_fields:212-223 write path uses the same resolution — destination write targeting for company rows could have been pointed at company_alias. The rerun abort prevented a load that would have written company rows into an alias table. That near-miss justifies gate-level RED (F3), not just naming fixes.
Fix work-order = report §5-6: F1 scope law-2 to spare PK-FK→law-1-ancestor leaves; F2 identity renames only via exact/whole-word alias-group match (kills token-fallback leak); F3 loud-RED: every identity key/explicit target must map to ≥1 SOURCE group. Regression fixture: contract with company_alias+person_alias ⇒ roots stay source-canonical + byte-identical replays.
