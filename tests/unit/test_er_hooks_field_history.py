"""FIX-42: er_field_history must record the ACTUAL winning survivorship
rule, not the hardcoded HIGHER_PRIORITY_SOURCE — and the losing values must
stay durable on EVERY destination, not only Postgres (the run spool ledger
is the destination-agnostic half)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest

import src.orchestrator.er_hooks as er_hooks
from src.orchestrator.er_hooks import (
    build_field_history_entries,
    field_history_reason,
    write_field_history_ledger,
    write_load_side_effects,
)


def test_reason_uses_the_actual_winning_rule():
    assert field_history_reason({"winning_rule": "numeric_max"}) == "NUMERIC_MAX"
    assert field_history_reason({"winning_rule": "longest"}) == "LONGEST"
    assert field_history_reason({"winning_rule": "measured_reliability"}) == "MEASURED_RELIABILITY"
    # the historical rule name maps to its historical label
    assert field_history_reason({"winning_rule": "priority"}) == "HIGHER_PRIORITY_SOURCE"
    # absent rule info degrades to the old label, never to a lie
    assert field_history_reason({}) == "HIGHER_PRIORITY_SOURCE"


def test_build_field_history_entries_carries_reason_and_losers():
    conflicts = [
        (
            "cluster-1",
            [
                {
                    "field": "revenue",
                    "values": [
                        {"origin": "o1", "value": 5},
                        {"origin": "o2", "value": 9},
                    ],
                    "selected_origin": "o2",
                    "selected_value": 9,
                    "winning_rule": "numeric_max",
                }
            ],
        )
    ]
    entries = build_field_history_entries({"company": conflicts}, table_for_type=lambda t: t)
    assert len(entries) == 1
    e = entries[0]
    assert e["entity_type"] == "company"
    assert e["id"] == "cluster-1"
    assert e["field"] == "revenue"
    assert e["reason"] == "NUMERIC_MAX"
    assert json.loads(e["attempted"]) == 5
    assert json.loads(e["new"]) == 9


class _RecordingSpool:
    def __init__(self):
        self.batches: dict[str, list[dict[str, Any]]] = {}

    def put_records(self, kind: str, entity_type: str, records):
        self.batches.setdefault(f"{kind}:{entity_type}", []).extend(records)
        return len(records)


def test_ledger_is_written_for_any_destination():
    """write_field_history_ledger takes a plain spool-like object — no
    Postgres isinstance gate: ClickHouse/mongo runs keep their losers too."""
    spool = _RecordingSpool()
    conflicts = {
        "company": [
            (
                "c1",
                [
                    {
                        "field": "name",
                        "values": [
                            {"origin": "o1", "value": "A"},
                            {"origin": "o2", "value": "B"},
                        ],
                        "selected_origin": "o1",
                        "selected_value": "A",
                        "winning_rule": "longest",
                    }
                ],
            )
        ]
    }
    n = write_field_history_ledger(spool, "run-1", conflicts, table_for_type=lambda t: t)
    assert n == 1
    rows = spool.batches["field_history:company"]
    assert rows[0]["reason"] == "LONGEST"
    assert rows[0]["run_id"] == "run-1"
    assert json.loads(rows[0]["attempted"]) == "B"


@pytest.mark.asyncio
async def test_write_load_side_effects_stamps_real_rule(monkeypatch):
    """End-to-end through the PG hook: the batched er_field_history INSERT
    rows carry NUMERIC_MAX, not the old constant."""
    captured: dict[str, list] = {}

    def fake_execute_batch(cur, sql, rows):
        captured["rows"] = list(rows)

    monkeypatch.setattr("psycopg2.extras.execute_batch", fake_execute_batch)
    monkeypatch.setattr(er_hooks, "_is_er_capable", lambda c: True)

    connector = MagicMock()
    connector._er_schema = "merge_engine"
    connector.execute_sql.return_value = []  # empty entity-map snapshot

    conflicts = {
        "company": [
            (
                "c1",
                [
                    {
                        "field": "revenue",
                        "values": [
                            {"origin": "o1", "value": 5},
                            {"origin": "o2", "value": 9},
                        ],
                        "selected_origin": "o2",
                        "selected_value": 9,
                        "winning_rule": "numeric_max",
                    }
                ],
            )
        ]
    }
    stats = write_load_side_effects(connector, "run-9", {}, {"company": ["c1"]}, conflicts)
    assert stats["history"] == 1
    history_row = next(r for r in captured["rows"] if len(r) == 8)
    assert history_row[7] == "run-9"
    assert history_row[5] == "NUMERIC_MAX"  # the reason slot
