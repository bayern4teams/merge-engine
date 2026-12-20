"""FIX-08 / FIX-14: the matches gate opens with anomalies, and splits
invalidate pending band pairs at the source of truth.

FIX-08 owner law: the anomaly guard computed at pre-load (largest cluster
share, flagged clusters) must ALSO reach the MATCHES gate payload as a table
(cluster size, share, avg linkage, mechanism labels where derivable), so
review STARTS from anomalies instead of page 1.

FIX-14 owner law (§D): after a reviewer splits a megacluster, pending pairs
whose members were evicted/re-scoped must be invalidated where they live —
``resolution_stats[entity]['pending_merge_candidates']`` — and never be
re-offered as merge candidates for members of the new sub-entities.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.orchestrator.nodes.human_nodes import (
    _build_matches_interrupt,
    _cluster_anomaly_rows,
    _invalidate_pending_after_splits,
)


def _rec(rid: str, name: str) -> dict[str, Any]:
    origin, table, row = rid.split(":")
    return {"_origin_id": origin, "_origin_table": table, "_origin_id_row": row, "name": name}


MEGA = [f"o:t:{i}" for i in range(35)]
SATELLITE = [f"o:t:{i}" for i in range(35, 37)]


def _gate_state() -> dict[str, Any]:
    mega_cluster = {
        "cluster_id": "c-mega",
        "record_ids": MEGA,
        "match_confidence": 0.91,
        "required_human_review": True,
        "match_evidence": {
            "pairs": [
                {
                    "a": MEGA[0],
                    "b": MEGA[1],
                    "confidence": 0.30,
                    "method": "fellegi_sunter",
                },
                {
                    "a": MEGA[1],
                    "b": MEGA[2],
                    "confidence": 0.28,
                    "method": "shared_domain",
                },
            ]
        },
    }
    small_cluster = {
        "cluster_id": "c-small",
        "record_ids": SATELLITE,
        "match_confidence": 0.98,
        "required_human_review": False,
    }
    return {
        "run_id": "r-anom",
        "entity_clusters": {"company": [mega_cluster, small_cluster]},
        "extracted_data": {
            "company": [
                _rec(rid, f"Company Number {i} Unrelated Names LLC")
                for i, rid in enumerate(MEGA + SATELLITE)
            ]
        },
        "resolution_stats": {
            "company": {
                "pending_merge_candidates": [
                    {"record_ids": [MEGA[0], "o:t:900"], "confidence": 0.8},
                    {"record_ids": ["o:t:901", "o:t:902"], "confidence": 0.8},
                ],
                "pair_adjudications": {
                    f"{MEGA[0]}|{MEGA[1]}": {
                        "decision": "separate",
                        "rule": "B1-name-disagree",
                        "rationale": "x",
                    }
                },
                "adjudication_counts": {"separate:B1-name-disagree": 1},
            }
        },
    }


def _gate_state_fixture() -> dict[str, Any]:
    return _gate_state()


gate_state = pytest.fixture(_gate_state_fixture)


def test_anomaly_rows_describe_the_megacluster():
    state = _gate_state()
    clusters = state["entity_clusters"]["company"]
    records = {r["name"]: r for r in state["extracted_data"]["company"]}
    records_by_id = {
        f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}": r
        for r in state["extracted_data"]["company"]
    }
    rows = _cluster_anomaly_rows(
        "company", clusters, records_by_id, state["resolution_stats"]["company"]
    )
    assert records  # sanity
    mega = next(row for row in rows if row["cluster_id"] == "c-mega")
    assert mega["size"] == 35
    assert mega["share"] == pytest.approx((35 - 1) / (37 - 1))
    assert mega["avg_linkage"] == pytest.approx((0.30 + 0.28) / 2)
    assert "fellegi_sunter" in mega["mechanisms"]
    assert "B1-name-disagree" in mega["adjudication_rules"]
    assert mega["flagged"] is True  # 35 unrelated names: incoherent on its face
    # biggest first
    assert rows[0]["cluster_id"] == "c-mega"


def test_matches_payload_carries_the_anomaly_table_and_split_bookkeeping(gate_state):
    payload = _build_matches_interrupt(gate_state)
    data = payload["data"]
    assert "cluster_anomalies" in data
    table = data["cluster_anomalies"]
    assert table, "anomaly table missing while a 35-record megacluster is present"
    top = table[0]
    assert top["cluster_id"] == "c-mega"
    assert set(top) >= {
        "entity_type",
        "size",
        "share",
        "avg_linkage",
        "mechanisms",
        "flagged",
    }
    # pre-seed the bookkeeping the FIX-14 write path produces: payload shows it
    gate_state["resolution_stats"]["company"]["pending_invalidated_by_splits"] = 34
    data2 = _build_matches_interrupt(gate_state)["data"]
    assert data2["pending_invalidated_by_splits"] == {"company": 34}


def test_payload_omits_rows_when_no_multi_record_cluster_exists():
    state = {
        "run_id": "r-clean",
        "entity_clusters": {"company": [{"cluster_id": "c1", "record_ids": ["o:t:1"]}]},
        "extracted_data": {"company": [_rec("o:t:1", "Solo Co")]},
        "resolution_stats": {},
    }
    data = _build_matches_interrupt(state)["data"]
    assert data["cluster_anomalies"] == []


def test_splits_invalidate_pending_pairs_at_the_source_of_truth():
    materialised = {
        "company": [
            {"cluster_id": "c-mega", "record_ids": MEGA[:3] + ["o:t:900"]},
        ]
    }
    stats = {
        "company": {
            "pending_merge_candidates": [
                # moot: member of the cluster the reviewer just split apart
                {"record_ids": [MEGA[0], "o:t:900"]},
                # re-scope: the other side touches a split member too
                {"record_ids": ["o:t:900", "o:t:901"]},
                # untouched: between two records far from this cluster
                {"record_ids": ["o:t:901", "o:t:902"]},
            ]
        }
    }
    out = _invalidate_pending_after_splits(
        materialised, [{"cluster_id": "c-mega", "entity_type": "company", "action": "split"}], stats
    )
    kept = out["company"]["pending_merge_candidates"]
    assert kept == [{"record_ids": ["o:t:901", "o:t:902"]}]
    assert out["company"]["pending_invalidated_by_splits"] == 2


def test_keep_decision_invalidates_nothing():
    materialised = {"company": [{"cluster_id": "c1", "record_ids": ["o:t:1", "o:t:2"]}]}
    stats = {"company": {"pending_merge_candidates": [{"record_ids": ["o:t:1", "o:t:9"]}]}}
    out = _invalidate_pending_after_splits(
        materialised, [{"cluster_id": "c1", "action": "keep"}], stats
    )
    assert out == stats


# ── FIX-36: decision memory round trip (opt-in, default OFF) ─────────────


def test_decision_memory_round_trip_decide_once_replay_reuses(tmp_path, monkeypatch):
    import importlib

    from src.orchestrator import decision_memory as dm

    node = importlib.import_module("src.orchestrator.nodes.resolve_entities")

    monkeypatch.delenv("MERGE_ENGINE_DECISION_MEMORY", raising=False)
    state = _gate_state()
    pair = frozenset({MEGA[0], "o:t:900"})
    store_path = tmp_path / "decisions.json"

    # run 1: the human answers this pair "keep_separate" at the gate.
    dm.DecisionMemory(store_path).record(
        node._band_question(state, "company", pair), "keep_separate"
    )

    # run 2 (same records, same band): memory applies it without asking.
    state2 = _gate_state()
    update = node.apply_remembered_decisions(
        {**state2, "entity_clusters": {}, "decision_memory_path": str(store_path)}
    )
    stats = update["resolution_stats"]["company"]
    assert stats["decisions_from_memory"] == 1
    assert {"record_ids": [MEGA[0], "o:t:900"], "confidence": 0.8} not in stats[
        "pending_merge_candidates"
    ]
    assert {"record_ids": ["o:t:901", "o:t:902"], "confidence": 0.8} in stats[
        "pending_merge_candidates"
    ]

    # the payload exposes hits/misses only when memory is enabled.
    state2["resolution_stats"]["company"] = stats
    data = _build_matches_interrupt({**state2, "decision_memory_path": str(store_path)})["data"]
    assert data["decision_memory"] == {"enabled": True, "hits": 1, "misses": 1}


def test_decision_memory_is_off_by_default(monkeypatch):
    import importlib

    node = importlib.import_module("src.orchestrator.nodes.resolve_entities")

    monkeypatch.delenv("MERGE_ENGINE_DECISION_MEMORY", raising=False)
    state = _gate_state()
    assert node.apply_remembered_decisions(state) == {}
    data = _build_matches_interrupt(state)["data"]
    assert data["decision_memory"] is None
