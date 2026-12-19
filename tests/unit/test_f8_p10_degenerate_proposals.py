"""F8 (I-11 axis-(b), owner-approved): the P10 run-relative proposals must
never propose a zero (or negative) ceiling from a mostly-zero population.

Measured failure (bench ²⁰/²¹): lookup-heavy corpora pin every entity that
cannot merge at a share of exactly 0 (an entity with <=1 clustered records is
pinned by definition), and clean entities sit at 0 NULL and 0 flagged
clusters — so the median ACROSS ENTITIES is 0 and the ceiling 2*median = 0.
chinook: largest_cluster_share ceiling 0, any merge aborts; zoominfo:
flagged ceiling 10 against a median drawn from a mostly-zero population.

F8 rule: each ceiling is proposed from the median of the population that
COULD move — for the largest-cluster share, entities that actually have
merges (clustered > 1); for any ceiling, when the voting median is 0, the
median of the positive movers. If nothing moved anywhere, the relative
proposal is inapplicable and the sanctioned absolute policy applies
("never a majority"; a flag count of one unit for a flagless corpus).
Every genuine violation must still fire with full force — the protective
scenarios at the bottom of this file pin that.
"""

from __future__ import annotations

import copy
import math
import random as _RNG

import pytest

from src.orchestrator.nodes.load_data import (
    _FLAGGED,
    _LARGEST_CLUSTER,
    _NULL_IDENTITY,
    pre_load_gate,
)


def state(
    spec: dict[str, list[int]],
    *,
    nulls: dict[str, int] | None = None,
    incoh: dict[str, int] | None = None,
) -> dict:
    """spec = {entity: [cluster sizes]}; nulls = {entity: k} NULLs k singletons;
    incoh = {entity: k} makes the first k cluster records carry
    mutually unrelated names (what P16's quality signals flag)."""
    extracted, clusters, maps, unmapped = {}, {}, {}, {}
    for e, sizes in spec.items():
        recs, cls, row = [], [], 0
        k_null = (nulls or {}).get(e, 0)
        k_incoh = (incoh or {}).get(e, 0)
        for ci, s in enumerate(sizes):
            ids = []
            for j in range(s):
                row += 1
                if s > 1:
                    if k_incoh:
                        rng = _RNG.Random(row * 7 + ci)
                        nm = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(8))
                        k_incoh -= 1
                    else:
                        nm = f"{e}-name-{ci}"
                else:
                    nm = f"{e}-solo-{row}"
                    if k_null > 0:
                        nm, k_null = None, k_null - 1
                recs.append(
                    {"_origin_id": "o", "_origin_table": e, "id": row, "name": nm, "val": f"v{row}"}
                )
                ids.append(f"o:{e}:{row}")
            cls.append({"cluster_id": f"{e}-c{ci}", "record_ids": ids})
        extracted[e], clusters[e] = recs, cls
        maps[e] = {"name": "name", "val": "val"}
        unmapped[e] = []
    return {
        "extracted_data": extracted,
        "entity_clusters": clusters,
        "unified_entities": {e: [] for e in spec},
        "field_mappings": maps,
        "unmapped_fields": unmapped,
    }


def gate(st, conf=None):
    return pre_load_gate(copy.deepcopy(st), conf)


def share(sizes: list[int]) -> float:
    n = sum(sizes)
    return (max(sizes) - 1) / (n - 1) if n > 1 else 0.0


def inv(g, key):
    return next(v for k, v in g["invariants"].items() if key in k)


LOOKUPS = {f"lookup{i}": [1] for i in range(12)}  # the chinook shape: pure singletons


# ── the degeneracy: a legitimate merge in a lookup-heavy corpus ─────────────
def test_lookup_heavy_corpus_proposes_a_nonzero_cluster_ceiling():
    st = state(LOOKUPS | {"albums": [2, 1, 1, 1]})  # one legitimate duplicate pair
    g = gate(st)
    ceiling = inv(g, "cluster")["threshold"]
    assert ceiling > 0, "a mostly-zero population must never propose a zero ceiling"
    assert not g["would_fail"], (
        "the engine's only legitimate merge aborted: ceiling "
        f"{ceiling} vs measured {inv(g, 'cluster')['measured']}"
    )


def test_chinook_shape_merge_of_00588_passes_where_it_measuredly_aborted():
    # the measured chinook abort: largest_cluster_share 0.0588 against ceiling 0
    sizes = [3] + [1] * 32  # 35 records, largest cluster 3 -> share 2/34
    assert math.isclose(share(sizes), 0.05882, abs_tol=1e-4)
    st = state(LOOKUPS | {"track": sizes})
    g = gate(st)
    assert not g["would_fail"], f"chinook shape still aborts: {g['entities_violating']}"


def test_a_single_mover_set_far_below_the_cap_passes_beside_structural_zeros():
    st = state(LOOKUPS | {"artist": [2, 2, 1, 1, 1, 1, 1, 1]})
    g = gate(st)
    assert inv(g, "cluster")["threshold"] > 0
    assert g["entities_violating"][_LARGEST_CLUSTER] == []


# ── protection: genuine violations still fire with FULL force ────────────────
def test_genuine_overmerge_still_fires_beside_clean_lookups():
    sizes = [98] + [1] * 2  # 98% of a 100-record entity in one cluster
    st = state(LOOKUPS | {"track": sizes})
    g = gate(st)
    assert inv(g, "cluster")["violated"], "F8 must not spare a 98% cluster"
    assert g["entities_violating"][_LARGEST_CLUSTER] == ["track"]


def test_majority_cluster_never_passes_even_as_the_only_mover():
    # the sanctioned "never a majority" cap binds the fallback too
    st = state(LOOKUPS | {"track": [4, 1, 1]})  # share 3/5 = 0.6 > the 1/2 cap
    g = gate(st)
    assert g["entities_violating"][_LARGEST_CLUSTER] == ["track"]


def test_two_overmerged_movers_are_both_still_refused():
    st = state({"a": [60] + [1] * 40, "b": [60] + [1] * 40})
    g = gate(st)
    assert sorted(g["entities_violating"][_LARGEST_CLUSTER]) == ["a", "b"]


# ── flagged clusters ─────────────────────────────────────────────────────────
def test_flag_storm_fires_and_the_zero_standard_still_binds_every_flag():
    # F8 keeps FULL protective force here: entities that achieved 0 flags set a
    # standard every flaggable peer must meet — the floor is strictly under 1,
    # so any integer flag count still fires, exactly as the zero ceiling did.
    clean = [2] * 8
    st = state(
        {"bad": [2] * 31, "solo": clean, "solo2": clean},
        incoh={"bad": 60, "solo": 2, "solo2": 2},
    )
    g = gate(st)
    assert inv(g, "flag")["measured"] >= 2, "fixture must actually flag"
    viol = g["entities_violating"][_FLAGGED]
    assert "bad" in viol, f"the flag storm must fire: {viol}"
    assert inv(g, "flag")["threshold"] > 0, "ceiling must never be displayed as zero"


# ── NULL identity ────────────────────────────────────────────────────────────
def test_null_bursts_still_fire_and_the_ceiling_is_never_displayed_zero():
    # Pinned protection (p10_attack): peers that achieved zero NULLs set the
    # standard; F8 changed no verdict here — any burst of >=2 NULLs outruns its
    # own 1-record slack — it only removed the degenerate DISPLAY of ceiling 0.
    big = [2] * 20 + [1] * 60  # 100 records, healthy pairs + singletons
    st = state({"company": big, **{k: v for k, v in LOOKUPS.items()}}, nulls={"company": 2})
    g = gate(st)
    assert inv(g, "null")["measured"] > 0, "fixture must carry NULLs"
    assert inv(g, "null")["threshold"] > 0, "ceiling must never be displayed as zero"
    assert g["entities_violating"][_NULL_IDENTITY] == ["company"], (
        "a NULL burst beside zero-NULL peers must still fire (unchanged by F8)"
    )


def test_a_grossly_null_entity_still_fires():
    st = state(
        {"company": [1] * 100, "clean_a": [2] * 20, "clean_b": [2] * 20},
        nulls={"company": 95},
    )
    g = gate(st)
    assert inv(g, "null")["measured"] >= 0.9
    assert g["entities_violating"][_NULL_IDENTITY] == ["company"], (
        "95% NULL identity must never be spared by a floor"
    )


# ── operator authority and the never-zero rule, everywhere ───────────────────
def test_operator_strict_zero_still_refuses_even_one_flag():
    st = state({"a": [2] * 5, "b": [2] * 5}, incoh={"a": 1})
    g = gate(st, {_FLAGGED: 0})
    assert g["would_fail"], "the operator's own number is used as given — F8 changes nothing here"


@pytest.mark.parametrize(
    "spec",
    [
        LOOKUPS,  # every ceiling population all-zero
        {"only": [1]},
        {"a": [2, 2], "b": [1] * 9},
    ],
    ids=["all-lookup", "single-solo", "one-mover-many-zeros"],
)
def test_ceilings_are_never_zero_or_negative(spec):
    g = gate(state(spec))
    for key in ("cluster", "null", "flag"):
        t = inv(g, key)["threshold"]
        assert math.isfinite(t), f"{key} ceiling {t} is not a positive number"
        assert t > 0, f"{key} ceiling {t} is not a positive number"
