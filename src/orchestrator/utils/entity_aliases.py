"""
Concept ↔ table-name matching helpers shared by pipeline nodes.

The LLM parses user requests into abstract entity concepts ("company",
"person"), while schema discovery and extraction operate on concrete
table names that differ per origin ("companies", "organizations").
These helpers bridge the two vocabularies with plural handling and
business-domain alias groups.
"""

from __future__ import annotations

# Names within a group refer to the same business concept.
#
# Widened 2026-07-30 (remediation #1 in merge-engine-remediation-1-to-6, project
# memory): added groups for finance/industry/technology_category/company_relation
# (previously absent entirely, so the heuristic floor could never find
# CompanyFinancials/CompanyIndustry/etc. no matter what the LLM proposed), and
# split "technology" and "skill" out of a single conflated group (they used to
# share one set, meaning `concept_matches("technology", "skill")` was True —
# wrong, those are two different destination tables). Also added the
# destination's actual (non-standard) "technologic"/"technologic_category"
# spellings as aliases, since neither matched the natural-English "technology"
# spelling before. This is now the single source of vocabulary the pipeline
# consults (Phase 3.1 of the fix-bugs follow-up plan deleted the fixed-enum
# entity_types.py this comment used to point to, since it had zero production
# importers and entity_grouping.py derives its vocabulary from what's actually
# discovered rather than a static list).
ALIAS_GROUPS: list[set[str]] = [
    {
        "company",
        "companies",
        "organization",
        "organizations",
        "org",
        "orgs",
        "firm",
        "firms",
        "business",
        "businesses",
    },
    {"person", "persons", "people", "staff", "individual", "individuals", "employee", "employees"},
    # Scholarly-publication family (I-1): the DBLP-ACM/DBLP-Scholar destinations
    # store "publication" while source tables say "papers"/"xml"/"dblp" —
    # without this group resolve_dest_table("paper", ["publication"]) found no
    # vocabulary and parse_request's I-1 reconciliation could not rename.
    {
        "publication",
        "publications",
        "paper",
        "papers",
        "article",
        "articles",
        "preprint",
        "preprints",
        "thesis",
        "theses",
        "conference",
        "conferences",
        "proceedings",
        "journal",
        "journals",
        "citation",
        "citations",
    },
    {"product", "products", "product_catalog", "catalog", "item", "items"},
    {"contract", "contracts", "deal", "deals", "agreement", "agreements"},
    {"founder", "founders", "org_founder", "org_founders", "cofounder", "cofounders"},
    {
        "investment_round",
        "investment_rounds",
        "funding_round",
        "funding_rounds",
        "investment",
        "investments",
        "funding",
        "round",
        "rounds",
    },
    {"location", "locations", "site", "sites", "address", "addresses", "place", "places"},
    {
        "contact",
        "contacts",
        "contact_point",
        "contact_points",
        "contact_info",
        "contact_information",
    },
    {
        "employment",
        "employments",
        "employment_history",
        "job",
        "jobs",
        "position",
        "positions",
        "experience",
        "experiences",
        "work_history",
    },
    {
        "education",
        "educations",
        "education_record",
        "education_records",
        "school",
        "schools",
        "degree",
        "degrees",
    },
    {"technology", "technologies", "tech", "technologic", "technologics"},
    {"skill", "skills", "competency", "competencies", "person_skill", "person_skills"},
    {
        "technology_category",
        "technology_categories",
        "tech_category",
        "tech_categories",
        "technologic_category",
        "technologic_categories",
    },
    {
        "finance",
        "finances",
        "financial",
        "financials",
        "companyfinancials",
        "revenue",
        "earnings",
        "budget",
        "budgets",
        "finance_budget",
        "currency_rate",
        "currency_rates",
        "finance_currency_rate",
    },
    {
        "industry",
        "industries",
        "companyindustry",
        "sector",
        "sectors",
        "industry_classification",
        "industryclassification",
        # FIX-19 (mobin v8): the industry home in this warehouse family is
        # the taxonomy-backed ``company_classification``. The SUBJECT-PREFIXED
        # spellings only -- deliberately NOT the bare ``classification``:
        # entity_grouping._strip_owning_prefix gates owning-prefix stripping
        # on ``_group_of(remainder)``, and a bare ``classification`` alias
        # would make IndustryClassification's remainder a "recognised
        # concept", silently merging the taxonomy/lookup table into the
        # company-industry group -- exactly the over-merge _table_key's
        # docstring guards against. With only the prefixed spellings here,
        # concept_matches("industry", "company_classification") matches via
        # _group_of(table) while grouping behaviour is unchanged.
        "company_classification",
        "companyclassification",
    },
    {
        "company_relation",
        "company_relations",
        "companyrelation",
        "relation",
        "relations",
        "affiliation",
        "affiliations",
    },
]


def _norm(name: str) -> str:
    """Normalize a table/concept name: lowercase, strip schema prefix, strip
    a trailing possessive apostrophe-s ("customer's" -> "customer") so a
    possessive table-name variant matches its base concept like any other
    plural variant does."""
    n = name.lower().split(".")[-1].strip()
    # Straight apostrophe and the Unicode "right single quotation mark"
    # (U+2019, escaped rather than literal to avoid ruff's RUF001
    # ambiguous-character warning) both show up in real-world table names.
    for suffix in ("'s", "\u2019s"):
        if n.endswith(suffix) and len(n) > len(suffix):
            n = n[: -len(suffix)]
            break
    return n


def _group_of(name: str) -> set[str] | None:
    n = _norm(name)
    for group in ALIAS_GROUPS:
        if n in group:
            return group
    return None


def concept_matches(concept: str, name: str) -> bool:
    """True when a table name plausibly holds records of the concept.

    Also matches compound/prefixed table names like "contact_email" or
    "contract_amendment" against their base concept ("contact", "contract") by
    splitting on "_" and checking each token — added 2026-07-30 (remediation #1,
    merge-engine-remediation-1-to-6 in project memory) after finding this
    fallback only existed in two of the ~5 call sites (extract_data.py's
    `_table_matches_entity`, select_entity_tables.py's `heuristic_candidates`),
    so `resolve_dest_table` (used by workflow_manager.py, resolve_entities.py,
    load_data.py, map_fields_node.py) silently could not find e.g.
    "contact_email" for concept "contact" at all. Centralizing it here fixes
    every call site at once instead of duplicating the fallback a third time.
    """
    c, n = _norm(concept), _norm(name)
    if c == n:
        return True
    # Simple singular/plural variants
    if n in (c + "s", c + "es") or c in (n + "s", n + "es"):
        return True
    gc, gn = _group_of(c), _group_of(n)
    if gc is not None and gc is gn:
        return True
    # Compound name fallback: "contact_email" -> tokens ["contact", "email"];
    # match if the concept equals/aliases any token (but not vice versa -- a
    # concept named "contact_info" shouldn't be split, only the table name is).
    # Gated on the WHOLE name not already being a recognized concept in its own
    # right: "org_founders" is itself a member of the founder group, and must
    # not ALSO token-match "company" just because "org" (one of its tokens)
    # happens to be a company alias -- a table that already has a precise
    # concept of its own never leaks into a different one via token-splitting.
    if "_" in n and gn is None:
        return any(concept_matches(concept, token) for token in n.split("_") if token)
    return False


def resolve_dest_table(concept: str, tables: list[str]) -> str | None:
    """Pick the destination table for a concept from available tables."""
    for t in tables:
        if _norm(t) == _norm(concept):
            return t
    for t in tables:
        if concept_matches(concept, t):
            return t
    return None


def resolve_dest_table_identity(concept: str, tables: list[str]) -> str | None:
    """FIX-58 F2: resolve a destination table for IDENTITY use ONLY through
    exact name identity or a whole-word alias-group membership match.

    The compound-token fallback in :func:`concept_matches` (added 2026-07-30
    for *recall* — finding ``contact_email`` for concept ``contact``) is the
    proven leak behind the issue #12 identity hijack: ``company`` token-matched
    ``company_alias`` and re-keyed the whole dependency tree. Identity keys
    (target_entities / entity_tables / explicit_target_entities) must never
    move through that door: ``paper -> publication`` (same alias group, whole
    word) stays; ``company -> company_alias`` (token substring of a different
    table) dies. Recall call sites keep :func:`resolve_dest_table`; this
    predicate is for the identity path only.
    """
    c = _norm(concept)
    gc = _group_of(c)
    for t in tables:
        if _norm(t) == c:
            return t
    if gc is not None:
        for t in tables:
            if _group_of(t) is gc:
                return t
    return None


def subject_prefixed(concept: str, subject: str) -> str:
    """The ``<subject>_<category>`` compound parse_request's generated
    vocabulary produces (FIX-19 root): subject and category joined by one
    underscore, both normalised. Kept as a function (not an f-string at the
    call sites) so the CONSTRUCTION is defined exactly once and the strip
    below can invert it instead of token-splitting blindly."""
    return f"{_norm(subject)}_{_norm(concept)}"


def subject_prefix_strip(concept: str, subject: str | None) -> str | None:
    """FIX-19: the raw category behind a ``<subject>_<category>`` compound.

    Returns ``concept`` minus the leading ``<subject>_`` ONLY when the
    concept was built by :func:`subject_prefixed` — strip-by-known-
    construction, never a blind token-split. That is what keeps the
    ``concept_matches`` compound-token guard (the ``gn is None`` gate that
    stops ``org_founders`` leaking into ``company``) load-bearing: nothing
    here ever splits a name whose owning subject is not the run's own
    subject. Returns None when there is no subject, no underscore, or the
    prefix is not the subject — the caller then has nothing extra to try.
    """
    if not subject:
        return None
    s = _norm(subject)
    c = _norm(concept)
    if not s or not c.startswith(s + "_"):
        return None
    remainder = c[len(s) + 1 :]
    return remainder or None


def resolve_dest_table_seq(concepts: list[str], tables: list[str]) -> str | None:
    """First destination table resolving for ANY candidate concept, in order.

    The FIX-19 pattern: try the compound form the generated vocabulary
    produces, then the subject-stripped raw category —
    ``resolve_dest_table_seq([compound, *subject_prefix_variants(...)],
    tables)``. Order matters (the compound wins when both resolve, so
    behaviour is a strict superset of ``resolve_dest_table``), and a
    resolution the compound already found is never re-decided.
    """
    for concept in concepts:
        resolved = resolve_dest_table(concept, tables)
        if resolved is not None:
            return resolved
    return None


def dest_resolution_variants(concept: str, subject: str | None) -> list[str]:
    """Ordered candidate concepts for destination resolution of ``concept``:
    itself first, then the subject-stripped raw category when the concept is
    a ``<subject>_<category>`` compound (FIX-19/FIX-51)."""
    variants = [concept]
    stripped = subject_prefix_strip(concept, subject)
    if stripped and stripped not in variants:
        variants.append(stripped)
    return variants


#: Subject words allowed by :func:`dest_resolution_variants_auto`: the two
#: entity concepts whose records ever get the ``<subject>_<category>``
#: treatment in practice. Keeping this a closed set of ALIAS-GROUP lookups
#: (not a corpus list) is what makes it a general construction law.
_SUBJECT_GROUP_CANONICALS = ("company", "person")


def dest_resolution_variants_auto(concept: str) -> list[str]:
    """FIX-51: :func:`dest_resolution_variants` for call sites that know
    only the concept name (ER/dependency prompt naming), never the run's
    scope. Still strip-by-known-construction, with two extra locks:

    * the WHOLE concept must not already be a recognised concept — an
      ``org_founders``-style compound that already names its own concept
      keeps its exact meaning (the leak precedent stays honoured);
    * the stripped-off prefix must be a member of a subject group
      (company-/person-family) — not an arbitrary token — so the only
      shapes ever re-analysed are ``<subject-word>_<rest>``.
    """
    variants = [concept]
    c = _norm(concept)
    if "_" not in c or _group_of(c) is not None:
        return variants
    prefix, _, remainder = c.partition("_")
    if not remainder:
        return variants
    group = _group_of(prefix)
    if group is None:
        return variants
    if not (group & {w for w in group if _matches_subject_canonical(w)}):
        return variants
    if remainder not in variants:
        variants.append(remainder)
    return variants


def _matches_subject_canonical(word: str) -> str | None:
    """``word`` itself when it is (or pluralises to) a subject canonical."""
    for canon in _SUBJECT_GROUP_CANONICALS:
        if word == canon or word in (canon + "s", canon + "es"):
            return canon
    return None
