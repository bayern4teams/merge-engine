"""F1 follow-ups pinned by `.handoff/GLEIF.xw-diag.md` (BENCH agent, 2026-12-02).

The destination contract's cluster-id column may be named anything
(`entity_id` in gleif/pagila/diffbot-style DDL; `id` only in google_v1/dblp
style). `_RESERVED_DEST_COLUMNS` recognizes the literal "id" only, and the
substring heuristic happily scores `reg_authority_entity_id` -> `entity_id`
at 0.8 ("entity_id" is a substring) — so a real run auto-mapped the
crosswalk-carrying registry key ONTO the destination's primary key
(measured: `company.entity_id` mis-mapping, `registration_number` NULL in
all 7,848 destination rows). The PRIMARY table's own primary-key column
must be unmappable however it is named (google_v1 review precedent).
"""

from __future__ import annotations

from typing import Any

import pytest

from src.mcp_server.tools.map_fields import map_fields_impl


class TestPrimaryKeyNeverAMappingTarget:
    """The mapper must not land a source field on the entity's own primary
    key, whatever that column is called (I-9 diag item 4)."""

    DDL_LIKE_SCHEMA = {
        "table": "company",
        "columns": [
            {"name": "entity_id", "type": "TEXT"},  # the PRIMARY KEY, contract name
            {"name": "legal_name", "type": "TEXT"},
            {"name": "registration_number", "type": "TEXT"},
            {"name": "_source_ids", "type": "TEXT"},
        ],
        "primary_key": "entity_id",
    }

    async def _map(self, unified: dict[str, Any]) -> dict[str, Any]:
        return await map_fields_impl(
            entity_type="company",
            unified_schema=unified,
            destination_schema=self.DDL_LIKE_SCHEMA,
            llm_config=None,  # heuristic path: the LLM is not the defect here
        )

    @pytest.mark.asyncio
    async def test_id_named_primary_key_excluded_by_name_suffix(self) -> None:
        # 'entity_id' ends in the cluster-id suffix; today the substring
        # heuristic takes it at 0.8. The contract forbids it.
        result = await self._map(
            {
                "reg_authority_entity_id": {
                    "type": "str",
                    "sample_value": "810 392 312",
                    "sample_values": ["810 392 312"],
                }
            }
        )
        assert result["field_mapping"].get("reg_authority_entity_id") is None
        assert any(u["field"] == "reg_authority_entity_id" for u in result["unmapped_fields"])

    @pytest.mark.asyncio
    async def test_generic_pk_name_excluded_via_primary_key_info(self) -> None:
        """Even a PK named something the substring heuristic would love
        ('lei' as this contract's own primary key) is never a target when
        primary_key says so — the loader generates that value itself."""
        schema = {
            "table": "company",
            "columns": [
                {"name": "lei", "type": "TEXT"},
                {"name": "legal_name", "type": "TEXT"},
            ],
            "primary_key": "lei",
        }
        result = await map_fields_impl(
            entity_type="company",
            unified_schema={"lei": {"type": "str", "sample_value": "X1", "sample_values": ["X1"]}},
            destination_schema=schema,
            llm_config=None,
        )
        assert result["field_mapping"].get("lei") is None

    @pytest.mark.asyncio
    async def test_real_columns_still_map(self) -> None:
        result = await self._map(
            {
                "legal_name": {"type": "str", "sample_value": "X AS", "sample_values": ["X AS"]},
                "orgnr": {
                    "type": "str",
                    "sample_value": "810392312",
                    "sample_values": ["810392312"],
                },
            }
        )
        assert result["field_mapping"]["legal_name"]["dest_column"] == "legal_name"
