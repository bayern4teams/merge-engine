"""FIX-09/10/11 + B1 guard: unit pins for the deterministic pair decider.

The rules are the owner-adjudicated law of
``.handoff/REALUSER_adjudication_wf_c45822d1.md`` section C (R1 scope gate,
R2 name + registrable-org-domain, R3 sibling/qualifier guard) plus the
forensics-proven B1 guard (domain identity NEVER carries when the normalized
names disagree — no hardcoded aggregator lists; path evidence decides).

Owner law binding every rule: the guard defaults to SEPARATE/HUMAN, never to
merge; every rule label here is what lands on the pair record at the gate.
"""

from __future__ import annotations

from src.mcp_server.tools.entity_adjudication import (
    SCOPED_TYPES,
    Decision,
    decide_pair,
)

# ── shape of the decision object ─────────────────────────────────────────


def test_decision_is_a_small_dataclass_with_the_contract_fields():
    d = decide_pair("company", {"name": "A", "website": "a.com"}, {"name": "A", "website": "a.com"})
    assert isinstance(d, Decision)
    assert d.decision in {"merge", "merge_proposal", "separate", "human"}
    assert isinstance(d.rule, str)
    assert d.rule
    assert isinstance(d.rationale, str)


# ── R1: scope-key gate for company-scoped fact types ─────────────────────


def test_scoped_types_are_the_eight_company_scoped_entities():
    assert (
        frozenset(
            {
                "company_location",
                "company_technographic",
                "company_contact",
                "company_employee_category",
                "company_financial",
                "company_investment_round",
                "company_experience",
                "relation_ship_type",
            }
        )
        == SCOPED_TYPES
    )


def test_r1_companyid_mismatch_separates_even_with_identical_labels():
    # The dominant false-candidate class of wf_c45822d1: identical labels on
    # facts of DIFFERENT companies. Scope mismatch decides before similarity.
    d = decide_pair(
        "company_employee_category",
        {"companyid_prefix": "EyIlNl79", "name": "Support and Customer Service"},
        {"companyid_prefix": "EkeecpeL", "name": "Support and Customer Service"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R1-scope")


def test_r1_contact_same_scope_different_phone_separates():
    d = decide_pair(
        "company_contact",
        {"companyid_prefix": "EupoMnj0", "contactstring": "+48-48225001900"},
        {"companyid_prefix": "EupoMnj0", "contactstring": "+48-22-5001930"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R1-payload")


def test_r1_contact_true_duplicate_merges():
    d = decide_pair(
        "company_contact",
        {"companyid_prefix": "EupoMnj0", "contactstring": "+48-22-500-1930"},
        {"companyid_prefix": "EupoMnj0", "contactstring": "+48225001930"},
    )
    assert d.decision == "merge"
    assert d.rule.startswith("R1-duplicate")


def test_r1_location_address_mismatch_separates():
    d = decide_pair(
        "company_location",
        {"companyid_prefix": "E1", "addressfull": "504 E Polk St, Coalinga, CA 93210"},
        {"companyid_prefix": "E1", "addressfull": "235 N 5th St, Coalinga, CA 93210"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R1-payload")


def test_r1_financial_unproven_payload_never_merges():
    d = decide_pair(
        "company_financial",
        {"companyid": "EkbWo7ne", "name": ""},
        {"companyid": "EkbWo7ne", "name": ""},
    )
    assert d.decision == "separate"


def test_r1_financial_same_fiscal_facts_merge_different_facts_separate():
    same = decide_pair(
        "company_financial",
        {"companyid": "E1", "year": "2022", "amount": "2786888282700", "currency": "KRW"},
        {"companyid": "E1", "year": "2022", "amount": "2786888282700", "currency": "KRW"},
    )
    assert same.decision == "merge"
    diff = decide_pair(
        "company_financial",
        {"companyid": "E1", "year": "2022", "amount": "2786888282700", "currency": "KRW"},
        {"companyid": "E1", "year": "2023", "amount": "3819344382440", "currency": "KRW"},
    )
    assert diff.decision == "separate"
    assert diff.rule.startswith("R1-payload")


def test_r1_relation_edge_key_is_the_merge_key_not_surfaceform():
    # R4: surfaceform is a canonicalization attribute, NEVER a merge key.
    d = decide_pair(
        "relation_ship_type",
        {
            "companyid": "c1",
            "relatedcompanyid": "r1",
            "relationtype": "subsidiary",
            "name": "Thales Alenia Space",
        },
        {
            "companyid": "c1",
            "relatedcompanyid": "r1",
            "relationtype": "subsidiary",
            "name": "Thales Alenia Space SAS",
        },
    )
    assert d.decision == "merge"
    other = decide_pair(
        "relation_ship_type",
        {"companyid": "c1", "relatedcompanyid": "r1", "relationtype": "subsidiary"},
        {"companyid": "c1", "relatedcompanyid": "r2", "relationtype": "subsidiary"},
    )
    assert other.decision == "separate"


def test_r1_relation_surfaceform_alone_never_proves_separate():
    d = decide_pair(
        "relation_ship_type",
        {"name": "Thales Alenia Space"},
        {"name": "Thales Alenia Space"},
    )
    assert d.decision == "separate"


def test_r1_experience_role_mismatch_separates():
    d = decide_pair(
        "company_experience",
        {"personname": "Kim", "role": "Founder"},
        {"personname": "Kim", "role": "CEO"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R1-payload")


# ── R2: name-normalized equality + registrable-org-domain proof ──────────


def test_r2_typo_twin_with_different_org_domains_separates():
    # DISH x 34 brand-vs-retailer: edit-distance-1 typos are name-equal, so
    # only the org-domain law decides — and it decides separate.
    d = decide_pair(
        "company",
        {"name": "DISH Satellite TV", "website": "dish.com"},
        {"name": "Dish Saatellite TV", "website": "weknowdish.com"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R2-domain-diff")


def test_r2_equal_name_different_domains_separates():
    d = decide_pair(
        "company",
        {"name": "Satellite Services", "website": "satelliteservicesofdaytona.com"},
        {"name": "Satellite Services", "website": "satelliteservicesllc.com"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R2-domain-diff")


def test_r2_equal_name_same_domain_is_a_proposal_never_silent_merge():
    d = decide_pair(
        "company",
        {"name": "Star Aviation Ltd", "website": "https://www.staraviation.com/about"},
        {"name": "Star Aviation Limited", "website": "staraviation.com"},
    )
    assert d.decision == "merge_proposal"
    assert d.rule.startswith("R2-same-domain")


def test_r2_no_website_either_side_is_human_not_merge():
    # The Main Street pair: '&' vs 'And' normalizes to equality, but with no
    # org proof on either side the decider refuses to decide. ROUND 2 tried
    # auto-merging this shape for the sheet's GD keep-group and the binding
    # P13 NEEDS-HUMAN verdict (same shape, two towns) vetoed it: empty-vs-
    # empty stays HUMAN; empty-vs-own-domain pairs keep R2-name-in-domain.
    d = decide_pair(
        "company",
        {"name": "Main Street Cable And Satellite", "website": ""},
        {"name": "Main Street Cable & Satellite", "website": ""},
    )
    assert d.decision == "human"


def test_r2_brand_second_domain_merges_retailer_never():
    def rec(name, site):
        return {"name": name, "website": site}

    # The brand's own second host (owned label + name spelled) merges…
    d = decide_pair(
        "company",
        rec("Satdish Network", "https://satdish.example"),
        rec("Satdish Network", "https://www.satdish-network.example"),
    )
    assert d.decision == "merge"
    assert d.rule == "R2-brand-domains"
    # …while the retailer on a front-loaded domain NEVER does (worst merge).
    r = decide_pair(
        "company",
        rec("Satdish Network", "https://satdish.example"),
        rec("Satdish Network", "https://weknowsatdish.example"),
    )
    assert r.decision == "separate"
    assert r.rule == "R2-domain-diff"
    # Two firms of one trade each suffix the shared generic name into their
    # own host: both name-derived, neither bare — the pinned separate class.
    t = decide_pair(
        "company",
        rec("Satellite Services", "satelliteservicesofdaytona.com"),
        rec("Satellite Services", "satelliteservicesllc.com"),
    )
    assert t.decision == "separate"


def test_r2_brand_twin_domains_merges_generic_head_never():
    # Sheet C0/C6 shape: the identical presentation of a distinctive brand
    # name on the brand's OWN two hosts (both labels open with the brand
    # token) is one firm — no full-name spelling required (a host that DID
    # spell the full name is the earlier R2-brand-domains class).
    m = decide_pair(
        "company",
        {"name": "Star Satellite Express", "website": "starsatellite.net"},
        {"name": "Star Satellite Express", "website": "starhomeservices.com"},
    )
    assert m.decision == "merge"
    assert m.rule == "R2-brand-twin-domains"
    # The sheet's P14 class: an industry CATEGORY word as the leading token
    # carries no brand signal — two firms titled 'Satellite Services' on two
    # 'satellite…' hosts separate whatever the domains look like.
    s = decide_pair(
        "company",
        {"name": "Satellite Services", "website": "satelliteservicesllc.com"},
        {"name": "Satellite Services", "website": "satelliteservicesofdaytona.com"},
    )
    assert s.decision == "separate"
    assert s.rule == "R2-domain-diff"


def test_r2_name_in_domain_admits_empty_website_keep_row():
    d = decide_pair(
        "company",
        {"name": "General Dynamics", "website": "generaldynamics.com"},
        {"name": "GENERAL DYNAMICS", "website": ""},
    )
    assert d.decision == "merge"
    assert d.rule == "R2-name-in-domain"
    # The admit is name-exactness of the HOST, not vibes: a bare name with
    # no site against an unrelated host stays proof-asymmetric.
    r = decide_pair(
        "company",
        {"name": "Acme Consulting", "website": "piecafe.com"},
        {"name": "Acme Consulting", "website": ""},
    )
    assert r.decision == "separate"
    assert r.rule == "R2-domain-one-sided"


def test_r3_family_shared_head_beside_B1_name_disagree():
    # Sibling divisions on one non-aggregator host keep together (C7).
    d = decide_pair(
        "company",
        {"name": "Boeing Commercial Airplane", "website": "boeing.com/x"},
        {"name": "Boeing Satellite Systems", "website": "boeing.com/y"},
    )
    assert d.decision == "merge"
    assert d.rule == "R3-family-shared-head"
    # A differently-headed entity on the same host still gets no identity.
    r = decide_pair(
        "company",
        {"name": "Empire Satellite", "website": "directv.com/d"},
        {"name": "Star Satellite", "website": "directv.com/e"},
    )
    assert r.decision == "separate"
    assert r.rule == "B1-name-disagree"
    # Numbered branches of the shared head separate (roman guard).
    n = decide_pair(
        "company",
        {"name": "Boeing Division II", "website": "boeing.com/a"},
        {"name": "Boeing Division I", "website": "boeing.com/b"},
    )
    assert n.decision == "separate"


def test_r3_org_unit_suffix_separates_boeing_mesa():
    # boeing_mesa mechanism pin — SUPERSEDED by sheet C7 (binding): at
    # company granularity the owner keeps ALL nine boeing.com rows together,
    # divisions and facility included; only a NUMBERED (roman) branch
    # separates, and a PERSON's org-unit tail keeps the old separation.
    d = decide_pair(
        "company",
        {
            "name": "Boeing Mesa Fire Department",
            "website": "boeing.com/features/2014/12/bca-fire-dept-12-01-14.page",
        },
        {"name": "The Boeing Company", "website": "boeing.com"},
    )
    assert d.decision == "merge"
    assert d.rule == "R3-family-unit"
    d2 = decide_pair(
        "company",
        {"name": "Boeing Division II", "website": "boeing.com/a"},
        {"name": "Boeing Division I", "website": "boeing.com/b"},
    )
    assert d2.decision == "separate"


def test_r2_same_name_conflicting_payloads_separate():
    # star29: identical generic label, full NON-matching payloads = firms
    # trading under the same label (the adjudication sheet's cluster law).
    d = decide_pair(
        "company",
        {"name": "Star Satellite", "summary": "Organization based in Colleyville, Texas"},
        {"name": "Star Satellite", "summary": "Satellite TV and rural internet provider"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R2-fact-conflict")


def test_r2_industry_label_dedupe_is_a_proposal():
    d = decide_pair(
        "company_industry",
        {"name": "Manufacture of textiles"},
        {"name": "Manufacture of Textiles"},
    )
    assert d.decision == "merge_proposal"
    # 2026-12 wave (disclosed): the label-dedupe law is vocab-driven
    # (entity_type_labels), so the rule is named for the law, not one corpus
    # entity type.
    assert d.rule == "R2-label-dedupe"


def test_r2_companyid_equality_merges():
    d = decide_pair(
        "company",
        {"name": "Widget", "companyid": "abc"},
        {"name": "Widget Inc", "companyid": "abc"},
    )
    assert d.decision == "merge"
    assert d.rule.startswith("R2-scope")


# ── R3: sibling / qualifier guard ────────────────────────────────────────


def test_r3_roman_numeral_suffix_separates():
    d = decide_pair(
        "company",
        {"name": "Concord Technologies I", "website": ""},
        {"name": "Concord Technologies V", "website": ""},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R3-sibling")


def test_r3_pure_suffix_addition_of_a_fund_word_is_human_never_auto_merge():
    # Techstars vs Techstars Ventures: brand-extension vs alias is NOT
    # decidable — only that family stays human.
    d = decide_pair(
        "company_investor",
        {"name": "Techstars", "website": ""},
        {"name": "Techstars Ventures", "website": ""},
    )
    assert d.decision == "human"


def test_r3_colloquial_alias_expansion_proposes_merge():
    # JP Morgan -> JP Morgan Chase: colloquial form of the legal name.
    d = decide_pair(
        "company_investor",
        {"name": "JP Morgan", "website": ""},
        {"name": "JP Morgan Chase", "website": ""},
    )
    assert d.decision in {"merge", "merge_proposal"}


def test_r3_disjoint_suffixes_after_long_prefix_separate():
    d = decide_pair(
        "company",
        {"name": "Directorate of Defense Territory of the Directorate"},
        {"name": "Directorate of Defense Component Deployment"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("R3-sibling")


def test_r3_person_given_name_mismatch_separates():
    for a, b in (
        ("Eren Ozmen", "Fatih Ozmen"),
        ("Svend Aage Jørgensen", "Orla Jørgensen"),
    ):
        d = decide_pair("person", {"name": a}, {"name": b})
        assert d.decision == "separate"
        assert d.rule.startswith("R3-person")


def test_r2_person_honorific_credentials_middle_initial_strip_merges():
    d = decide_pair("person", {"name": "Mr. David J. Strobel"}, {"name": "David Strobel"})
    assert d.decision in {"merge", "merge_proposal"}
    e = decide_pair("person", {"name": "Mr. Mike Greenley M.sc. Pmp"}, {"name": "Mike Greenley"})
    assert e.decision in {"merge", "merge_proposal"}


# ── B1: domain identity NEVER carries when names disagree ────────────────


def test_b1_shared_domain_different_names_separate():
    # dealer29: directvdealer.com is shared dealer infrastructure — but the
    # rule is generic: path/name evidence, no aggregator domain lists.
    d = decide_pair(
        "company",
        {"name": "Personal Touch Satellites", "website": "directvdealer.com"},
        {"name": "Arkansas Satellite & Wireless, Inc.", "website": "directvdealer.com"},
    )
    assert d.decision == "separate"
    assert d.rule.startswith("B1")


def test_b1_shared_domain_different_names_and_paths_separate():
    d = decide_pair(
        "company",
        {"name": "Personal Touch Satellites", "website": "directvdealer.com"},
        {
            "name": "Capital Satellites TV",
            "website": "directvdealer.com/new-jersey/trenton/capital-satellites-tv",
        },
    )
    assert d.decision == "separate"
    assert d.rule.startswith("B1")


def test_b1_same_site_infix_brand_words_stay_separate():
    # dish_same_site: 'A Direct DISH Satellite TV' contains the brand tokens
    # but is NOT a prefix-alias; same site is not identity across names.
    d = decide_pair(
        "company",
        {"name": "DISH Satellite TV", "website": "dish.com"},
        {"name": "A Direct DISH Satellite TV", "website": "dish.com"},
    )
    assert d.decision == "separate"


def test_b1_no_shared_field_at_all_separates():
    # the18: boilerplate-only agreement; two names, no overlap, no proof.
    d = decide_pair(
        "company",
        {"name": "'L-GRUPP'", "summary": "Satellite telecommunications organization"},
        {"name": "'AMEKSKOM'", "summary": "Telecommunications satellite activities"},
    )
    assert d.decision == "separate"


# ── corpus_stats frequency hook (FIX-01/07) ──────────────────────────────


def test_aggregator_frequency_hook_downgrades_same_domain_proposal_to_human():
    stats = {"domain_head_counts": {"directvdealer.com": 29}}
    base = decide_pair(
        "company",
        {"name": "Satellite Services", "website": "directvdealer.com"},
        {"name": "Satellite Services Co", "website": "directvdealer.com"},
    )
    assert base.decision == "merge_proposal"  # hook default-off: corpus silent
    hooked = decide_pair(
        "company",
        {"name": "Satellite Services", "website": "directvdealer.com"},
        {"name": "Satellite Services Co", "website": "directvdealer.com"},
        corpus_stats=stats,
    )
    assert hooked.decision == "human"
    assert hooked.rule.startswith("B1-aggregator")


def test_corpus_stats_none_keeps_every_rule_byte_identical():
    pair_args = (
        "company",
        {"name": "Widget Corp", "website": "widget.com"},
        {"name": "Widget Corp", "website": "widget.com"},
    )
    assert decide_pair(*pair_args) == decide_pair(*pair_args, corpus_stats=None)


def test_r2_partial_name_without_org_proof_is_human_not_separate():
    # Abbreviation alias the token math cannot bridge: undecided, not
    # disproven — the band still gets its honest look (never a silent merge).
    d = decide_pair(
        "company",
        {"name": "Acme International Corp", "city": "Berlin"},
        {"name": "Acme Intl Corporation", "city": "Berlin"},
    )
    assert d.decision == "human"
    assert d.rule.startswith("R2-name-partial")
