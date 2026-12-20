"""P16 attack (round r1): defects found against commit ee6b00f, written as strict xfails.

Each xfail has a control that passes today (the same fixture on the case the code does handle),
so the xfail fails for the stated reason and a fix flips it to XPASS(strict) -> remove the marker.
Run: TMPDIR=$PWD/.tmp .venv/bin/python -m pytest tests/part1/test_p16_attack.py -q -p no:cacheprovider
"""

from __future__ import annotations

import time

import pytest

from src.mcp_server.tools.cluster_quality import quality_signals
from src.orchestrator.nodes.load_data import build_reconciliation_report

# 60 real-looking company names (no generated syllables): short names are the point.
BASES = [
    "Barclays",
    "Tesco",
    "Vodafone",
    "Unilever",
    "Diageo",
    "Rolls-Royce",
    "AstraZeneca",
    "BP",
    "Shell",
    "National Grid",
    "Burberry",
    "Aviva",
    "Prudential",
    "Rio Tinto",
    "Anglo American",
    "Compass Group",
    "Experian",
    "Pearson",
    "Sage",
    "Intertek",
    "Halma",
    "Whitbread",
    "Next",
    "Kingfisher",
    "Ocado",
    "Wise",
    "Rightmove",
    "Admiral",
    "Berkeley",
    "Persimmon",
    "Barratt",
    "Bellway",
    "Hiscox",
    "Beazley",
    "Schroders",
    "Abrdn",
    "Ashtead",
    "Bunzl",
    "DCC",
    "Mondi",
    "Glencore",
    "Greggs",
    "Frasers",
    "Currys",
    "Dunelm",
    "Rotork",
    "Weir",
    "Smiths",
    "Renishaw",
    "Spectris",
    "Victrex",
    "Senior",
    "Cobham",
    "Serco",
    "Capita",
    "Mitie",
    "Royal Mail",
    "Stagecoach",
    "FirstGroup",
    "easyJet",
]
PEOPLE = [
    (f, last)
    for f in ("John", "Mary", "Robert", "Linda", "James", "Karen")
    for last in ("Smith", "Jones", "Brown", "Davis", "Wilson")
]


def _run(groups):
    clusters, names = [], {}
    for i, g in enumerate(groups):
        ids = []
        for j, v in enumerate(g):
            names[f"{i}_{j}"] = v
            ids.append(f"{i}_{j}")
        clusters.append({"cluster_id": f"c{i}", "record_ids": ids})
    return quality_signals(clusters, names)


# ── D2: legal-suffix variants of one company are false-flagged ───────────────────────────────
def test_control_case_and_typo_variants_are_not_flagged():
    groups = [[b, b.upper(), b.lower()] for b in BASES]
    assert _run(groups)["flagged_count"] == 0


def test_legal_suffix_variants_of_one_company_are_not_flagged():
    groups = [[b, f"{b} Limited", f"THE {b} PLC"] for b in BASES]
    out = _run(groups)
    # a healthy corpus: P10 would count every flag, so a handful at most
    assert out["flagged_count"] <= len(groups) // 20, (out["flagged_count"], len(groups))


# ── D3: reordered / initialled person names are false-flagged ────────────────────────────────
def test_control_identical_person_names_are_not_flagged():
    assert _run([[f"{f} {last}", f"{f} {last}"] for f, last in PEOPLE])["flagged_count"] == 0


def test_reordered_and_initialled_person_names_are_not_flagged():
    groups = [[f"{f} {last}", f"{last}, {f}", f"{f[0]}. {last}"] for f, last in PEOPLE]
    out = _run(groups)
    assert out["flagged_count"] <= len(groups) // 20, (out["flagged_count"], len(groups))


# ── D1: the gate preview and the load node both build the report; the second call compares a run with itself
def _state(clusters, path, run_id):
    recs = [
        {"_origin_id": "o", "_origin_table": "t", "_origin_id_row": i, "company_name": f"Name {i}"}
        for i in range(1, 7)
    ]
    return {
        "run_id": run_id,
        "extracted_data": {"company": recs},
        "entity_clusters": {"company": clusters},
        "quality_history_path": str(path),
    }


def _cl(*groups):
    return [
        {"cluster_id": f"c{i}", "record_ids": [f"o:t:{r}" for r in g]} for i, g in enumerate(groups)
    ]


def _bcubed(state):
    return build_reconciliation_report(state, {}, [])["entities"]["company"]["quality"]["bcubed"]


def test_control_run_two_differs_from_run_one(tmp_path):
    p = tmp_path / "h.json"
    assert _bcubed(_state(_cl([1, 2, 3], [4, 5, 6]), p, "run1")) is None
    assert _bcubed(_state(_cl([1], [2], [3], [4, 5, 6]), p, "run2")) < 1.0


def test_rebuilding_the_report_within_one_run_does_not_compare_the_run_to_itself(tmp_path):
    p = tmp_path / "h.json"
    _bcubed(_state(_cl([1, 2, 3], [4, 5, 6]), p, "run1"))
    run2 = _cl([1], [2], [3], [4, 5, 6])
    preview = _bcubed(_state(run2, p, "run2"))  # final-approval gate (workflow_manager)
    final = _bcubed(_state(run2, p, "run2"))  # load_data_node's report
    assert preview is not None
    assert preview < 1.0
    assert final == pytest.approx(preview)


# ── D4: the report goes quadratic on exactly the failure it exists to detect (one giant cluster) ──
def _giant_seconds(n):
    import random

    rng = random.Random(0)
    syl = ["ka", "ri", "to", "men", "sol", "vex", "dar", "lin", "mor", "pel", "qui", "zan"]
    names = {f"r{i}": "".join(rng.choice(syl) for _ in range(5)) for i in range(n)}
    clusters = [
        {"cluster_id": "g", "record_ids": list(names)},
        {"cluster_id": "s", "record_ids": ["x"]},
    ]
    names["x"] = "Zed"
    t = time.perf_counter()
    quality_signals(clusters, names)
    return time.perf_counter() - t


def test_control_small_cluster_is_fast():
    assert _giant_seconds(50) < 2.0


def test_cost_of_one_giant_cluster_is_not_quadratic():
    small, big = _giant_seconds(300), _giant_seconds(1200)  # 4x the names
    assert big < 8 * small + 0.5, (small, big)  # linear ~4x, quadratic ~16x


# ══ r2 (commit 4438fe3) ══════════════════════════════════════════════════════════════════════
def _ctx_plus(cluster):
    """40 coherent clusters (so the run has a threshold) plus the one under test; True if it is flagged."""
    groups = [[b, f"{b} Limited"] for b in BASES[:40]] + [cluster]
    out = _run(groups)
    return f"c{len(groups) - 1}" in out["flagged_clusters"]


def test_r2_control_fused_names_without_junk_are_flagged():
    assert _ctx_plus(["Vodafone", "Tesco", "Shell"])
    assert _ctx_plus(["Acme Widgets", "Zyxwv Holdings"])


@pytest.mark.xfail(
    strict=True,
    reason="containment via joined-string find: a 1-char record name ('e', 's', 'a') is 'contained' in every name holding that letter and bridges the groups",
)
def test_r2_one_junk_one_letter_name_does_not_mask_a_fused_cluster():
    assert _ctx_plus(["Vodafone", "Tesco", "Shell", "e"])
    assert _ctx_plus(["Acme Widgets", "Zyxwv Holdings", "s"])


def test_r2_control_same_order_person_names_are_not_flagged():
    groups = [[f"{f} {last}", f"{f} Q. {last}", f"{f} {last}".upper()] for f, last in PEOPLE]
    assert _run(groups)["flagged_count"] == 0


@pytest.mark.xfail(
    strict=True,
    reason="a pure two-token reorder ('Patricia Williams' / 'Williams, Patricia') is flagged: each token is 8 of 17 chars, just under 'half' because of the separator",
)
def test_r2_pure_two_name_reorder_is_not_flagged():
    first = ("Patricia", "Elizabeth", "Jennifer", "Christopher", "Katherine", "Alexander")
    last = ("Williams", "Anderson", "Martinez", "Robinson", "Thompson", "Gonzalez")
    groups = [[f"{f} {s}", f"{s}, {f}"] for f in first for s in last]
    out = _run(groups)
    assert out["flagged_count"] == 0, (out["flagged_count"], len(groups))


def _giant_distinct_names(n):
    import random

    rng = random.Random(0)
    syl = ["ka", "ri", "to", "men", "sol", "vex", "dar", "lin", "mor", "pel", "qui", "zan"]
    names = {f"r{i}": "".join(rng.choice(syl) for _ in range(4)) + f" {i}" for i in range(n)}
    names["x"] = "Zed"
    return names


def _giant_distinct_scan_chars(n):
    """(characters scanned by str.find over joined-text haystacks during one
    quality_signals call, total joined text size). Counted through sys.setprofile
    c_call events — a pure-function count, identical on every machine, so the
    gate cannot flip with runner speed (a wall-clock ratio can: LESSONS
    2026-12-20, measured fail/pass/fail/fail across hosts)."""
    import sys

    names = _giant_distinct_names(n)
    clusters = [
        {"cluster_id": "g", "record_ids": list(names)},
        {"cluster_id": "s", "record_ids": ["x"]},
    ]
    scanned = 0

    def _profile(frame, event, arg):
        nonlocal scanned
        if (
            event == "c_call"
            and getattr(arg, "__name__", "") == "find"
            and isinstance(getattr(arg, "__self__", None), str)
            and len(arg.__self__) > 1000
        ):
            scanned += len(arg.__self__)

    sys.setprofile(_profile)
    try:
        quality_signals(clusters, names)
    finally:
        sys.setprofile(None)
    return scanned, len("\n".join(names.values()))


@pytest.mark.xfail(
    strict=True,
    reason="containment scan still str.find-anchored: the count of characters scanned is ~2*n*total_text, i.e. quadratic in the corpus, machine-invariantly (measured: ratio 20004x at n=10000)",
)
def test_r2_giant_cluster_cost_is_near_linear_past_ten_thousand_names():
    # C5: reason=assert re-anchored from a wall-clock ratio to counted str.find
    # operations per FIX-56 (FIXER WAVE PROMPT, endorsed option 1): the 20x ratio
    # sat at a 1.4x margin over measured 27.8x and flipped strict-XPASS on fast
    # runners; the scanned-character count is the same number on any hardware, so
    # this gate cannot pass or fail based on runner speed. Threshold 10x total
    # text = a few linear passes; the defect scans ~2n passes.
    # approved=owner (FIXER WAVE PROMPT), 2026-12-20; review=2027-12-20
    scanned, total_text = _giant_distinct_scan_chars(10000)
    assert scanned < 10 * total_text, (scanned, total_text)
