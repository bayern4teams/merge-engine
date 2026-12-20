"""FIX-30 + FIX-44: the pre-load gate payload.

FIX-30: a mandatory per-entity withheld-domains TRUTH TABLE, first key of
the payload — rows withheld, reason, percent. A fully-withheld entity is
flagged, never silent (59% of a real run once lived buried in an
exemptions dict).

FIX-44: the cardinality/DQ report — per-entity discard counts, fan-out
ratios, withheld-by-cap lists and truncation names, so the operator sees
every value the pipeline touched.
"""

from __future__ import annotations

from typing import Any

from src.orchestrator.nodes.load_data import pre_load_gate


def _state() -> dict[str, Any]:
    company_rows = [
        {"id": f"c{i}", "legal_name": f"Acme {i}", "revenue": 10, "junk_field": "x"}
        for i in range(10)
    ]
    return {
        "run_id": "gate-test",
        "target_entities": ["company", "orphan"],
        "extracted_data": {
            "company": company_rows,
            "orphan": [{"id": f"o{i}", "weird": i} for i in range(4)],
        },
        "field_mappings": {
            "company": {
                "legal_name": {"dest_column": "name", "confidence": 0.9},
                "revenue": {"dest_column": "revenue", "confidence": 0.9},
            },
            "orphan": {},
        },
        "unmapped_fields": {
            "company": [
                {
                    "field": "junk_field",
                    "reason": "No matching destination column found; destination schema is authoritative",
                },
            ],
            "orphan": [
                {
                    "field": "weird",
                    "reason": "No matching destination column found; destination schema is authoritative",
                },
            ],
        },
        "unified_entities": {
            "company": [
                {
                    "id": "c1",
                    "_cluster_id": "c1",
                    "legal_name": "Acme 1",
                    "_conflicts": [
                        {
                            "field": "revenue",
                            "values": [
                                {"origin": "o1", "value": 1},
                                {"origin": "o2", "value": 2},
                                {"origin": "o3", "value": 3},
                            ],
                            "selected_value": 3,
                            "winning_rule": "numeric_max",
                        }
                    ],
                    "_multivalue": {
                        "contacts": [{"value": f"v{i}", "origin": "o1"} for i in range(60)]
                    },
                    "_aggregate_truncated": {
                        "description": {"dropped_segments": 2, "union_chars": 9000}
                    },
                }
            ],
            "orphan": [],
        },
        "entity_clusters": {},
    }


def test_withheld_domains_is_first_payload_key():
    gate = pre_load_gate(_state(), contract_tables=["companies"])
    assert next(iter(gate.keys())) == "withheld_domains"


def test_per_entity_table_has_reason_and_percent():
    gate = pre_load_gate(_state(), contract_tables=["companies"])
    wd = gate["withheld_domains"]
    assert set(wd) >= {"company", "orphan"}
    comp = wd["company"]
    assert comp["rows_withheld"] == 0  # every company row carries a mapped field
    assert comp["fields_withheld"] == 1
    assert comp["reasons"]["no_home"] == 1
    assert 0.0 <= comp["percent_withheld"] <= 100.0
    assert comp["fully_withheld"] is False


def test_fully_withheld_entity_is_flagged_not_silent():
    gate = pre_load_gate(_state(), contract_tables=["companies"])
    orphan = gate["withheld_domains"]["orphan"]
    assert orphan["rows_withheld"] == 4
    assert orphan["percent_withheld"] == 100.0
    assert orphan["fully_withheld"] is True
    assert "orphan" in gate["entities_fully_withheld"]


def test_contract_refusal_reason_classified():
    state = _state()
    state["unmapped_fields"]["company"] = [
        {"field": "is_public", "reason": "incompatible: boolean into enum column"}
    ]
    gate = pre_load_gate(state, contract_tables=["companies"])
    assert gate["withheld_domains"]["company"]["reasons"]["contract_refusal"] == 1


def test_cardinality_report_counts_drops_fanout_and_truncations():
    gate = pre_load_gate(_state(), contract_tables=["companies"])
    rep = gate["cardinality_report"]
    comp = rep["per_entity"]["company"]
    assert comp["fields"]["revenue"]["values_dropped_single"] == 2  # 3 values, 1 winner
    assert comp["fields"]["contacts"]["fan_out_max"] == 60
    assert comp["fields"]["contacts"]["withheld_by_cap"] == 10  # default cap 50
    assert comp["fields"]["description"]["truncated_segments"] == 2
    assert "revenue" in gate["cardinality_report"]["named_drops"]["company"]
    assert comp["fan_out_ratio"] >= 1.0


def test_hierarchy_collapsed_flags_are_reported():
    state = _state()
    state["unified_entities"]["company"][0]["_data_quality_flags"] = [
        "hierarchy candidate collapsed (no parent link home): 3 members, 3 distinct locations"
    ]
    gate = pre_load_gate(state, contract_tables=["companies"])
    flags = gate["cardinality_report"]["per_entity"]["company"]["flags"]
    assert any("hierarchy candidate collapsed" in f for f in flags)


class TestRunReportOverrides:
    """Wave FIX-33/FIX-37: the permanent run report must carry the typed-ack
    override and the tracing degraded flag — the on-disk record tells the truth
    even when nobody watched the logs."""

    def test_operator_override_rides_the_report(self):
        from src.orchestrator.nodes.load_data import build_reconciliation_report

        ack = {
            "ack": "I ACKNOWLEDGE THE RISK AND LOAD ANYWAY",
            "violated_invariants": ["coverage_pct"],
        }
        state = {
            "run_id": "r-1",
            "human_feedback": {"threshold_override": ack},
        }
        report = build_reconciliation_report(state, {}, [])
        assert report["operator_override"] == ack
        # no override -> key present as None (absence must be explicit, not missing)
        plain = build_reconciliation_report({"run_id": "r-2"}, {}, [])
        assert plain["operator_override"] is None

    def test_tracing_status_stamped_on_disk(self, tmp_path, monkeypatch):
        import json

        from src.orchestrator.nodes import load_data as ld

        monkeypatch.setattr(ld, "_RUN_REPORTS_DIR", tmp_path)
        path = ld._write_run_report({"run_id": "r-9"})
        assert path is not None
        with open(path, encoding="utf-8") as fh:
            payload = json.loads(fh.read())
        assert "tracing" in payload
