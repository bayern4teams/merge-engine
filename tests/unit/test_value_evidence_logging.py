"""F1b — value-evidence phase exits must be readable from the log alone.

Measured (D4): on the live gleif runs the phase exited through the silent
`if not anchors: return 0` path — zero log lines — and the bench agent had
to reconstruct the reason from the raw spool. Every exit is now a line.
"""

from __future__ import annotations

import logging

from src.mcp_server.tools.map_fields import (
    _HEURISTIC_ACCEPT,
    _apply_value_evidence_phase,
)

_DEST = ("company", "legal_name")


def _anchor_field() -> str:
    return "legal_name"


_SCHEMA = {
    "legal_name": {"type": "str", "sample_values": ["METALLCO AS", "ECO AS", "NO AS"]},
    "navn": {"type": "str", "sample_values": ["METALLCO AS", "ECO AS", "NO AS"]},
    "post_nr": {"type": "str", "sample_values": ["0178", "0566", "0855"]},
}
_MAPPING = {
    "legal_name": {"dest_table": "company", "dest_column": "legal_name"},
}
_CANDIDATES = {_DEST: {"name": "legal_name", "type": "TEXT"}}


def test_no_anchor_is_logged_not_silent(caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        mapped = _apply_value_evidence_phase(
            ["navn"], {}, {"navn": {"type": "str", "sample_values": ["X", "Y"]}}, _CANDIDATES
        )
    assert mapped == 0
    lines = " ".join(r.getMessage() for r in caplog.records)
    assert "anchor" in lines.lower(), "the no-anchors exit must say 'no anchors'"


def test_anchors_present_but_nothing_accepted_is_logged(caplog) -> None:
    """Samples too low-cardinality to carry evidence (post codes vs company
    names): the phase abstains AND says it abstained, with the bar it
    could not clear implied by the count."""
    samples = ["A" + "x" * i for i in range(12)]
    schema = {
        "legal_name": {"type": "str", "sample_values": ["METALLCO AS", "ECO AS", "NO AS"]},
        "random_guid": {"type": "str", "sample_values": samples},
    }
    assert _HEURISTIC_ACCEPT > 0.5
    with caplog.at_level(logging.DEBUG):
        mapped = _apply_value_evidence_phase(["random_guid"], dict(_MAPPING), schema, _CANDIDATES)
    assert mapped == 0
    lines = " ".join(r.getMessage() for r in caplog.records)
    assert "value evidence" in lines.lower()
    assert "0" in lines, "the exit line names how many fields it mapped"


def test_accepted_mapping_is_logged(caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        mapped = _apply_value_evidence_phase(["navn"], dict(_MAPPING), dict(_SCHEMA), _CANDIDATES)
    assert mapped == 1
    lines = " ".join(r.getMessage() for r in caplog.records)
    assert "value evidence" in lines.lower()
    assert "navn" in lines
