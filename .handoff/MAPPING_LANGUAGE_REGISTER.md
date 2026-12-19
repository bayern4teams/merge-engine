# MAPPING LANGUAGE REGISTER — all possible mapping kinds vs what the app supports (2026-12-19, grounded in mobin_schema_v8 dump)
Owner mandate: record ALL possible mappings. Status: ✅ works | ⚠️ works but unguarded/partial | ❌ not expressible.

| # | Mapping kind | Example (mobin/real) | Status | Where / why |
|---|---|---|---|---|
| 1 | Direct 1:1 | entityname→company.company_name | ✅ | core map action |
| 2 | Many:1 COALESCE merge | linkedin/twitter/facebook→company_contact.social | ✅ | is_coalesced, cost-model governed |
| 3 | Cross-table within FK family | relationtype→relation_ship_type.code | ⚠️ | dest_family.py widens candidates to 1-hop FK relatives — but ghost-row side effects ungoverned (issue #7 B1) |
| 4 | One-to-many ROW fan-out (record→N rows) | contactstring+contacttype→N company_contact rows (phone/email/social discriminated) | ❌ | no row-multiplication in mapping language; loader writes ≤1 child row per parent row |
| 5 | Composite/derived (A+B→C) | first_name+last_name→person full name; address parts→address | ❌ | COALESCE only, no expressions. NOTE: mobin person stores FIRST/LAST separately — diffbot single `name` needs splitting: the REVERSE composite, also ❌ |
| 6 | Deterministic transforms | 'd1989-12-11'→founded_year::smallint 1989; '10001+'(employees)→employee_count; '$1.2B'→numeric revenue | ❌ | no transform registry; type guard only REJECTS (founded_year lost). Needs code-side registry, not LLM |
| 7 | Enum-domain mapping | ispublic True→ownership_type label | ❌ today | G-10: pg_enum never read (grep: zero) |
| 8 | Safe type coercion | text numeric '5000'→integer | ⚠️ | guard rejects mismatches; no normalization step |
| 9 | Multi-value → junction | industry '["a","b"]'→N company_classification rows | ❌ | no array handling, no row multiplication (#4) |
| 10 | Conditional per-row | contacttype==email→email col, ==phone→phone col | ❌ | one column per field, no CASE logic |
| 11 | new_column / destination DDL | — | ❌ BY DESIGN | forbidden, pinned by tests (issue #4 C3) |
| 12 | Supertype provisioning | writing company MUST also put id in entity (mobin: relation_ship/contract_party/event_entity/news_entity FK to entity.id) | ❌ NO CONCEPT | app writes only mapped tables; if mobin expects entity rows for every company/person, every FK to entity breaks — OWNER to confirm inheritance mechanism |
| 13 | Generic-pattern mapping (curated rules) | investor→relation_ship(+relationship_type code, extra_info jsonb); funding round→event+event_type+event_entity; technographics→product(+product_classification) | ❌ | needs a destination PATTERN PACK (D-10 proposed) — name-matching cannot find these homes |
| 14 | Identity/provenance | companyid→anything | ❌ SHOULD BE ❌ | D-9: pipeline-owned (_cluster_id ids, _source_ids, cluster_lookup); must be removed from LLM space |
Also invisible to family widening: mobin's constraint-free helper tables (company_operating_countries, company_primary_contact, person_primary_contact, person_current_employer, person_career_events — no id/PK in dump) — if they carry no FK constraints, build_family_map never sees them (it reads REAL FKs by design).
