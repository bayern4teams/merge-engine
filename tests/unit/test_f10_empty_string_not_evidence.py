"""F10 (bench D-item (a), linkedin comps): an empty/blank value is MISSING data,
not an identifier. The pinned contract already says a missing value is "not
evidence either way" for None (TestDeterministicIdentityKeys.
test_missing_value_on_either_side_is_not_evidence_either_way) — but the
None-only guards let the EMPTY STRING through, so two records that both left a
field blank scored a full EXACT agreement on it.

Measured on the real linkedin delta (3/97 social_profile rows carry username=''
— the "3/97-NULL username entity" of the gate reports): two blank-username
profiles on DIFFERENT platforms (stackoverflow.com/users/917095 vs
facebook.com/100006688487591) scored 0.406-0.874 — above the review bar, fed by
''=='' as a whole-field match — and the fitted/relational pass put such pairs
into one mega-cluster (largest_cluster_share = 0.875 in all three linkedin
comps, every violating list containing social_profile).

Belt (bench's words): k>1 blank-username records must not co-cluster.
"""

from __future__ import annotations

from src.mcp_server.tools.resolve_entities import (
    _AUTO_MATCH,
    _comparison_level,
    _compute_heuristic_confidence,
    _normalize,
    _resolve_core,
    _score_pair,
)

LEVEL_NULL = "null"


def _profile(rid: str, username: str | None, url: str, network: str) -> dict:
    rec: dict = {
        "_origin_id": "linkedin",
        "_origin_table": "social_profile",
        "id": rid,
        "url": url,
        "network": network,
        "updated_at": "2026-05-23 13:48:06.560",  # batch load: equal for ALL rows
    }
    if username is not None:
        rec["username"] = username
    return rec


class TestBeltBlankKeysMustNotCoCluster:
    def test_blank_username_pair_never_reaches_the_auto_bar(self) -> None:
        # The exact real-world shape: same empty username, different platforms.
        a = _profile("15499764062626203324", "", "stackoverflow.com/users/917095", "stackoverflow")
        b = _profile("12353547038755721547", "", "facebook.com/100006688487591", "facebook")
        assert _compute_heuristic_confidence(a, b, None, None, None) < _AUTO_MATCH

    def test_same_platform_blank_pair_stays_below_the_review_bar(self) -> None:
        # Measured pre-fix: 0.874 — above auto_exclude, in the review band, on
        # ''=='' username + same-domain url. Different people (users/917095 vs
        # users/1562229) must not produce an auto-match edge.
        a = _profile("15499764062626203324", "", "stackoverflow.com/users/917095", "stackoverflow")
        b = _profile("280493246742622875", "", "stackoverflow.com/users/1562229", "stackoverflow")
        assert _compute_heuristic_confidence(a, b, None, None, None) < _AUTO_MATCH

    def test_k_blank_username_records_do_not_co_cluster(self) -> None:
        # The bench belt, verbatim: k>1 blank-username records must not land in
        # one cluster via any auto-match edge.
        rows = [
            _profile("1", "", "stackoverflow.com/users/917095", "stackoverflow"),
            _profile("2", "", "stackoverflow.com/users/1562229", "stackoverflow"),
            _profile("3", "", "facebook.com/100006688487591", "facebook"),
            _profile("4", "", "twitter.com/someuser", "twitter"),
        ]
        res = _resolve_core("social_profile", rows, None, None, "social_profile")
        keys = {f"linkedin:social_profile:{r['id']}" for r in rows}
        merged = [
            pair
            for pair in res["scored_pairs"]
            if pair[2] >= _AUTO_MATCH and pair[0] in keys and pair[1] in keys
        ]
        assert merged == []

    def test_whitespace_only_is_blank_too(self) -> None:
        a = _profile("1", "   ", "stackoverflow.com/users/917095", "stackoverflow")
        b = _profile("2", "", "stackoverflow.com/users/1562229", "stackoverflow")
        assert _compute_heuristic_confidence(a, b, None, None, None) < _AUTO_MATCH

    def test_null_username_shape_is_unaffected_and_stays_merged_apart(self) -> None:
        # Measured pre-fix: even genuine NULLs co-cluster here — 3/3 shared
        # fields (network, batch timestamp, registrable domain) scored every
        # profile pair a full 1.0 once the username is missing. The domain
        # half of the fix (same domain + both sides carry a distinct path is
        # not an identity agreement) must bring this below the auto bar.
        a = _profile("1", None, "stackoverflow.com/users/917095", "stackoverflow")
        b = _profile("2", None, "stackoverflow.com/users/1562229", "stackoverflow")
        assert _compute_heuristic_confidence(a, b, None, None, None) < _AUTO_MATCH


class TestLevelsAndKeys:
    def test_blank_agreement_is_a_null_level_not_exact(self) -> None:
        level, _ = _comparison_level("", "")
        assert level == LEVEL_NULL
        level, _ = _comparison_level("  ", "")
        assert level == LEVEL_NULL

    def test_real_values_still_agree_exactly(self) -> None:
        level, _ = _comparison_level("janedoe", "janedoe")
        assert level == "exact"

    def test_byte_identical_and_root_domain_contracts_untouched(self) -> None:
        # Protective half of the path fix: byte-identical urls and the bare
        # domain vs a path URL stay full matches (the pinned boeing contract).
        # (field_name here is the CANONICAL key, as every caller passes it.)
        level, _ = _comparison_level("https://x.com/a", "https://x.com/a", _normalize, "domain")
        assert level == "exact"
        level, _ = _comparison_level(
            "https://www.boeing.com/careers", "boeing.com", _normalize, "domain"
        )
        assert level == "exact"
        # Two distinct paths of one host are not one deterministic key: such
        # a pair settles nothing and must not auto-merge on the website alone.
        assert (
            _score_pair(
                {"name": "Boeing Defense", "website": "boeing.com/careers"},
                {"name": "The Boeing Company", "website": "boeing.com/about-us"},
                None,
                deterministic_fields={"website"},
            )
            < _AUTO_MATCH
        )

    def test_empty_website_is_not_a_deterministic_key(self) -> None:
        # Two different companies both with an empty website must not merge.
        a = {"name": "Alpha Widgets", "website": ""}
        b = {"name": "Beta Gadgets", "website": ""}
        assert _score_pair(a, b, None, deterministic_fields={"website"}) < _AUTO_MATCH

    def test_blank_on_one_side_of_a_unique_id_is_not_a_conflict_either(self) -> None:
        # "Not evidence either way" must be symmetric: a blank identity column
        # cannot veto a merge that other evidence supports, exactly like None
        # in the pinned contract test.
        from src.mcp_server.tools.resolve_entities import _has_conflicting_identity

        assert not _has_conflicting_identity(
            {"name": "Acme", "email": ""}, {"name": "Acme", "email": "a@b.com"}
        )
        assert not _has_conflicting_identity(
            {"name": "Acme", "email": "   "}, {"name": "Acme", "email": None}
        )

    def test_genuine_unique_id_conflict_still_vetoes(self) -> None:
        # Protective half: real disagreements keep vetoing, at full force.
        from src.mcp_server.tools.resolve_entities import _has_conflicting_identity

        assert _has_conflicting_identity(
            {"name": "Acme", "email": "a@b.com"}, {"name": "Acme", "email": "c@d.com"}
        )
