"""I-9: the mapping gate payload must carry one row PER SUPPLYING ORIGIN (F1, 2026-12-02).

Measured shape (docs/BENCH_ISSUES.md I-9): on a multi-origin same-shape suite the
gate emitted mapping rows for exactly ONE origin and every sibling origin's
identically-named columns read UNMAPPED to the box scorer
(`score.py score_mapping` pops predictions keyed
(origin_id, bare_table, source_column)). The mapping DECISION is shared across
origins by design (one unified field name, one destination column); only the
provenance differs per origin — so the row builder must EXPAND each mapped
field across the (origin, table) pairs that actually supply it.
"""

from __future__ import annotations

from typing import Any

from src.orchestrator.nodes.human_nodes import _build_mapping_rows


def _multi_origin_state() -> dict[str, Any]:
    """A febrl-shaped state: two origins, same table name, same columns."""
    cols = [{"name": "given_name"}, {"name": "surname"}]
    return {
        "schemas": {
            "a": {"tables": [{"name": "people", "full_name": "public.people", "columns": cols}]},
            "b": {"tables": [{"name": "people", "full_name": "public.people", "columns": cols}]},
        },
        "entity_tables": {
            "person": [
                {"origin_id": "a", "table": "people"},
                {"origin_id": "b", "table": "people"},
            ]
        },
        "field_mappings": {
            "person": {
                "given_name": {
                    "dest_column": "given_name",
                    "dest_table": "person",
                    "confidence": 1.0,
                },
                "surname": {"dest_column": "surname", "dest_table": "person", "confidence": 0.9},
            }
        },
        "unmapped_fields": {},
    }


class TestMultiOriginMappingRows:
    def test_map_row_expanded_to_every_supplying_origin(self) -> None:
        rows, _unmapped = _build_mapping_rows(_multi_origin_state())
        map_rows = [r for r in rows if r["action"] == "map"]
        assert {(r["origin_id"], r["table"], r["source_field"]) for r in map_rows} == {
            ("a", "public.people", "given_name"),
            ("b", "public.people", "given_name"),
            ("a", "public.people", "surname"),
            ("b", "public.people", "surname"),
        }

    def test_shared_decision_carried_on_every_expanded_row(self) -> None:
        rows, _unmapped = _build_mapping_rows(_multi_origin_state())
        given = [r for r in rows if r["action"] == "map" and r["source_field"] == "given_name"]
        assert len(given) == 2
        # The mapping decision is the shared part — identical on every row.
        assert {r["dest_column"] for r in given} == {"given_name"}
        assert {r["dest_table"] for r in given} == {"person"}
        assert {r["confidence"] for r in given} == {1.0}

    def test_row_tagged_with_one_origin_still_expands(self) -> None:
        """The discovered-schema path tags one (last-writer) origin on the row
        itself; expansion must not be suppressed by that single tag."""
        state = _multi_origin_state()
        state["field_mappings"]["person"]["given_name"]["origin_id"] = "b"
        state["field_mappings"]["person"]["given_name"]["table"] = "public.people"
        state["field_mappings"]["person"]["given_name"]["source_field"] = "given_name"
        rows, _unmapped = _build_mapping_rows(state)
        origins = {
            r["origin_id"]
            for r in rows
            if r["action"] == "map" and r["source_field"] == "given_name"
        }
        assert origins == {"a", "b"}

    def test_single_origin_behaviour_unchanged(self) -> None:
        """One supplying origin ⇒ exactly one row — the pre-fix contract (and
        every existing gate test) must keep passing byte-identically."""
        state = _multi_origin_state()
        state["schemas"].pop("b")
        state["entity_tables"]["person"] = [{"origin_id": "a", "table": "people"}]
        rows, _unmapped = _build_mapping_rows(state)
        map_rows = [r for r in rows if r["action"] == "map"]
        assert {(r["origin_id"], r["table"], r["source_field"]) for r in map_rows} == {
            ("a", "public.people", "given_name"),
            ("a", "public.people", "surname"),
        }

    def test_no_provenance_row_still_emitted_unattributed(self) -> None:
        """Without discovered schemas the row keeps today's empty
        origin/table tag — the UI round-trip contract (test_mapping_gate)."""
        rows, _unmapped = _build_mapping_rows(
            {
                "field_mappings": {
                    "company": {"org_title": {"dest_column": "name", "confidence": 0.9}},
                },
                "unmapped_fields": {},
            }
        )
        assert len(rows) == 1
        assert rows[0]["origin_id"] == ""
        assert rows[0]["table"] == ""
