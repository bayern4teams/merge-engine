"""F1 (2026-12-02): value evidence must map what English name matching can't.

Measured on the box gleif_norway run (`20261201-1229_00ea57b_s2gleifn`,
logs/debug.log read-only): the field-mapping LLM call for the 29 undecided
fields TIMED OUT twice (`llm_decided=0` after 6 minutes), every Norwegian
column fell to the heuristic name tiers, and all of them died with "No
matching destination column found" — `navn`/`post_sted`/`post_nr` never
reach an English-substring destination column. The cross pairs the scorer
needs are then dead at the comparison projection (see
`.handoff/GLEIF.xw-diag.md`: 100% empty cross intersections).

The engine does not need the LLM (or a Norwegian vocabulary — no new
constants) to see these alignments: the VALUES already say them. `navn`
carries the same company-name strings as the exact-mapped `legal_name`;
`orgnr` carries the same registration numbers as an exact-mapped
`registration_number` field, up to separator formatting. A field whose
sample values agree with an already-mapped field's values belongs on that
field's destination column (coalesced), whatever the two fields are called.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.mcp_server.tools.map_fields import map_fields_impl

_DEST = {
    "table": "company",
    "columns": [
        {"name": "entity_id", "type": "TEXT"},
        {"name": "legal_name", "type": "TEXT"},
        {"name": "registration_number", "type": "TEXT"},
        {"name": "city", "type": "TEXT"},
        {"name": "postal_code", "type": "TEXT"},
        {"name": "country", "type": "TEXT"},
        {"name": "employee_count", "type": "TEXT"},
        {"name": "_source_ids", "type": "TEXT"},
    ],
    "primary_key": "entity_id",
}


def _samples(values: list[Any]) -> dict[str, Any]:
    return {"type": "str", "sample_value": values[0], "sample_values": list(values)}


async def _map(unified: dict[str, Any]) -> dict[str, Any]:
    # llm_config=None: the heuristic path. The LLM being down (the measured
    # box condition) must not be the thing that kills cross-language mapping.
    return await map_fields_impl(
        entity_type="company",
        unified_schema=unified,
        destination_schema=dict(_DEST),
        llm_config=None,
    )


class TestValueEvidenceMapping:
    @pytest.mark.asyncio
    async def test_foreign_name_field_lands_where_its_values_live(self) -> None:
        """navn (Norwegian) carries the same strings as exact-mapped
        legal_name → must map onto legal_name (coalesced), not die as
        UNMAPPED."""
        result = await _map(
            {
                "legal_name": _samples(["METALLCO AS", "ORIGEA AS", "ECO MATERIALS COLLECT AS"]),
                "navn": _samples(["METALLCO AS", "ORIGEA AS", "ECO MATERIALS COLLECT AS"]),
            }
        )
        entry = result["field_mapping"].get("navn")
        assert entry is not None, "value evidence must map navn onto legal_name"
        assert entry["dest_column"] == "legal_name"
        assert entry["is_coalesced"] is True

    @pytest.mark.asyncio
    async def test_case_and_formatting_differences_still_agree(self) -> None:
        """post_sted vs city: same city names, different case → agreement."""
        result = await _map(
            {
                "city": _samples(["OSLO", "BERGEN", "TRONDHEIM"]),
                "post_sted": _samples(["Oslo", "Bergen", "Trondheim"]),
            }
        )
        entry = result["field_mapping"].get("post_sted")
        assert entry is not None
        assert entry["dest_column"] == "city"

    @pytest.mark.asyncio
    async def test_identifier_separator_variants_agree(self) -> None:
        """orgnr "810 392 312" vs registration_number "810392312": the same
        numbers written two ways (measured agreement class on 5052/5052 of
        the gleif truth cross pairs)."""
        result = await _map(
            {
                "registration_number": _samples(["810392312", "816121892", "916000001"]),
                "orgnr": _samples(["810 392 312", "816 121 892", "916 000 001"]),
            }
        )
        entry = result["field_mapping"].get("orgnr")
        assert entry is not None
        assert entry["dest_column"] == "registration_number"

    @pytest.mark.asyncio
    async def test_different_values_do_not_map(self) -> None:
        """The guard against over-mapping: same SHAPE (digit strings),
        completely different values → the field stays unmapped."""
        result = await _map(
            {
                "registration_number": _samples(["810392312", "816121892", "916000001"]),
                "phone_id": _samples(["55201123", "55992211", "22110044"]),
            }
        )
        assert result["field_mapping"].get("phone_id") is None

    @pytest.mark.asyncio
    async def test_single_shared_value_is_not_evidence(self) -> None:
        """One overlapping sample ("NO" == "NO") is coincidence-level
        evidence; agreement needs repeated values on both sides."""
        result = await _map(
            {
                "country": _samples(["NO"]),
                "orgform": _samples(["NO", "AS", "ASA"]),
            }
        )
        assert result["field_mapping"].get("orgform") is None

    @pytest.mark.asyncio
    async def test_incompatible_anchor_column_still_refused(self) -> None:
        """Value evidence never bypasses the type-compatibility guard:
        numbers into a column whose declared type rejects them stay
        refused."""
        schema = {
            "table": "company",
            "columns": [
                {"name": "entity_id", "type": "TEXT"},
                {"name": "employee_count", "type": "INTEGER"},
                {"name": "legal_name", "type": "TEXT"},
            ],
            "primary_key": "entity_id",
        }
        result = await map_fields_impl(
            entity_type="company",
            unified_schema={
                # legal_name itself can't take these (text into a TEXT column
                # is fine) — anchor on legal_name and send TEXT values whose
                # anchor lands legally; then prove the NUMERIC-typed column's
                # own exact match still refuses incompatible samples.
                "employee_count": {
                    "type": "str",
                    "sample_value": "174 employees",
                    "sample_values": ["174 employees", "320 employees", "12 employees"],
                },
                "ansatte_count": _samples(["174 employees", "320 employees", "12 employees"]),
            },
            destination_schema=schema,
            llm_config=None,
        )
        # exact name 'employee_count' -> INTEGER column must be refused (text
        # samples), so it cannot anchor 'ansatte_count' onto that column.
        assert result["field_mapping"].get("employee_count") is None
        assert result["field_mapping"].get("ansatte_count") is None
