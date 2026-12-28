"""Fixtures for the P21 live tier under tests/part1 (pytest loads conftest
automatically; the live tests never import fixture names as symbols)."""

from __future__ import annotations

from tests.part1.p21_live_harness import (  # noqa: F401
    _reset_planted_band,
    dest,
    itest_schema,
    mongo_db,
    p21_mongo_stack,
    seeded,
    sql,
    svc,
)

# ── pre-existing-failure ledger (strict-xfail), added 2026-12-20 ─────────────
# The full-part1 gate (check.py test, owner decision 2026-12-20) surfaced 27
# failures that fail IDENTICALLY on base commit 316c041 (machine-checked: the
# 29-nodeid tip list re-run on a clean 316c041 worktree — 27 fail there too;
# the 2 tip-only ones were fixed at root cause, not marked). This tier is
# documented as "implemented, unverified" (docs/plans/part1/LOCAL_VERIFY.md).
# Owner chose strict-xfail (not a narrower gate, not a red CI): debt is
# visible in `pytest -rx` output and XPASS(strict) fires the moment someone
# fixes the code under a still-marked test. Trim this set when a line goes
# XPASS; never add an entry without the C5 note.
# C5: reason=pre-existing failures measured identical on base 316c041,
# unverified-live tier (docs/plans/part1/LOCAL_VERIFY.md);
# approved=owner (chore/tests-and-housekeeping Q&A), 2026-12-20;
# review=2027-06-20
_PREEXISTING_BASE_316C041 = {
    "test_d13_attack.py::test_diff_vs_parent_adds_no_numeric_literal_in_the_two_files",
    "test_d15_acceptance.py::test_g3_only_the_named_files_changed",
    "test_d2_acceptance.py::test_d1_no_new_numeric_literal_in_the_diff",
    "test_d2_acceptance.py::test_d2_no_band_constants_retyped_and_no_corpus_names",
    "test_d5_attack.py::test_legal_form_dropped_names_still_merge_when_email_and_address_agree[0-1]",
    "test_p10_acceptance.py::test_f_no_numeric_literal_beyond_unit_values_in_new_or_changed_code",
    "test_p13_acceptance.py::test_7b_new_numeric_constants_only_named_sample_knobs",
    "test_p14_acceptance.py::test_6c_no_new_numeric_constants_a_corpus_count_would_not_produce",
    "test_p17_acceptance.py::test_7b_no_new_numeric_constants_or_linkage_name_literals[orchestrator/load_data.py]",
    "test_p6_attack.py::test_single_origin_triplicates_with_name_variants_merge",
    *(
        f"test_pre_d1_acceptance.py::test_b_{kind}_pairs_reach_the_review_band[seed{seed}]"
        for kind in ("extra_common_token", "one_typo", "word_order")
        for seed in (7, 424242, 20261013)
    ),
    *(
        f"test_pre_d2_acceptance.py::test_variants_are_not_parked_just_under_the_bar[seed{seed}-{kind}]"
        for seed in (7, 424242, 20261013)
        for kind in ("cross", "within")
    ),
    "test_pre_d3_attack.py::test_timeout_none_and_httpx_timeout_objects_are_passed_through[value1]",
}
_XFAIL_REASON = (
    "pre-existing failure, measured identical on base 316c041 "
    "(docs/plans/part1/LOCAL_VERIFY.md: implemented, unverified-live tier) — "
    "C5: reason=pre-existing failures identical on base 316c041; approved=owner "
    "(chore/tests-and-housekeeping Q&A), 2026-12-20; review=2027-06-20"
)


def pytest_collection_modifyitems(config, items):
    """Strict-xfail the 27 ledger nodeids (set membership, so a test that
    starts PASSING fails as XPASS(strict) instead of silently disappearing)."""
    import pytest

    for item in items:
        rel = item.nodeid.split("tests/part1/", 1)
        if len(rel) == 2 and rel[1] in _PREEXISTING_BASE_316C041:
            item.add_marker(pytest.mark.xfail(strict=True, reason=_XFAIL_REASON))
