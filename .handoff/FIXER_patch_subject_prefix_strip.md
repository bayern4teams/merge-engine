# FIXER PATCH PROPOSAL — subject-prefix stripping in concept resolution (alias bug root fix; DRAFT, no code without owner GO) — 2026-12-19

**Symptom (verified):** run wf_c45822d1 mapped 0 fields for company_experience/company_industry although destination HAS experience + company_classification (+classification/taxonomy). Root chain:
1. parse_request builds category names as `<subject>_<category>` (generated vocabulary).
2. `entity_aliases.concept_matches` splits only compound TABLE names, never compound CONCEPTS (guard `gn is None`, entity_aliases.py:204-213 — guard itself is load-bearing, keep it: org_founders precedent).
3. ALIAS_GROUPS lack underscore forms ('companyindustry' in, 'company_industry' out; 'company_experience' nowhere).
4. resolve_dest_table → None → map_fields_node stubs an EMPTY schema (its own issue-#4 weakness) → LLM says 'no destination column provided'.

**Fix (general, D-6-safe):** at the call sites that KNOW the run's subject and raw category (parse_request produces them), attempt resolution with the raw category token when the compound form fails: `resolve_dest_table_seq([f"{subject}_{cat}", cat], tables)` — strip-by-known-construction, not blind token-split, so the org_founders leak guard stays intact. Plus ONE vocabulary extension: add 'classification','classifications','companyclassification' to the industry ALIAS_GROUP (mobin's industry home is company_classification; 'classification' generically = taxonomy-backed industry in this warehouse family).
**Acceptance pins:** (1) diffbot run: company_experience→experience, company_industry→company_classification (DEBUG 'Destination family map'+ENTER dest_columns>2); (2) org_founders leak test still passes; (3) no per-table hardcoded name anywhere; (4) when BOTH compound and stripped forms fail, node logs WARNING 'no destination table for concept X' INSTEAD of sending an empty stub (fail-loud companion, G-5 family).
**Secondary (same file, later round):** entity-supertype provisioning question must be answered by owner before mapping ANY FK-to-entity data (see DECISION open-questions).
