"""Cross-origin pairs must use the run's declared field mapping when comparing
(F1 / gleif xw-recall-0, docs/BENCH_ISSUES.md I-9-adjacent, 2026-12-02).

Measured on the box run's own spool (`20261201-1229_00ea57b_s2gleifn_full_DRAFT`,
read-only): a true GLEIF↔Brreg cross pair carries the identical name string
under raw keys `navn` (Brreg) and `legal_name` (GLEIF); `_project_to_canonical`
routes raw names ONLY through the English `_CANONICAL_FIELD_HINTS`, so `navn`
never reaches a shared slot, the pair's comparison intersection is ~empty, and
the pair is excluded — the run predicted 0/5052 cross-source pairs.
The engine already learned the alignment (`navn`->name, `legal_name`->name —
mapping accuracy 0.756 proves it); resolve just never receives it.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.mcp_server.tools.resolve_entities import resolve_entities_impl

# Field-name/shape taken from the real gleif_norway pair class; values invented.
_ENHETER = {
    "_origin_id": "enheter",
    "_origin_table": "public.enhet",
    "_origin_id_row": "916000001",
    "orgnr": "916000001",
    "navn": "EXEMPEL CONSULTING AS",
    "post_sted": "OSLO",
    "post_nr": "0123",
    "post_land": "NO",
    "epost": "post@exempel.no",
}
_GLEIF = {
    "_origin_id": "gleif",
    "_origin_table": "public.gleif_lei",
    "_origin_id_row": "549300EXMPL0TESTTEST01",
    "lei": "549300EXMPL0TESTTEST01",
    "legal_name": "EXEMPEL CONSULTING AS",
    "city": "Oslo",
    "postal_code": "0123",
    "country": "NO",
    "reg_authority_entity_id": "916000001",
}
# The shape the field-mapping stage produces for this suite (dest table is the
# entity's own `company` contract table; keys are the run's unified field names).
_DECLARED_MAPPING = {
    "navn": "name",
    "legal_name": "name",
    "post_sted": "city",
    "city": "city",
    "post_nr": "postal_code",
    "postal_code": "postal_code",
    "post_land": "country",
    "country": "country",
    "orgnr": "registration_number",
    "reg_authority_entity_id": "registration_number",
}


def _records() -> list[dict[str, Any]]:
    return [dict(_ENHETER), dict(_GLEIF)]


class TestDeclaredMappingProjection:
    @pytest.mark.asyncio
    async def test_true_cross_pair_merges_when_mapping_is_declared(self) -> None:
        result = await resolve_entities_impl(
            entity_type="company",
            records=_records(),
            field_mapping=dict(_DECLARED_MAPPING),
        )
        clusters = result["clusters"]
        assert len(clusters) == 1, (
            "identical name/address/postal/registration values under mapped-"
            f"equivalent raw keys must cluster, got {len(clusters)} clusters"
        )
        assert result["auto_matched"] == 1

    @pytest.mark.asyncio
    async def test_no_mapping_keeps_todays_behaviour(self) -> None:
        """Default (no declared mapping) must be byte-identical to the current
        English-hints-only projection: this pair stays unresolved (2 clusters)."""
        result = await resolve_entities_impl(entity_type="company", records=_records())
        assert len(result["clusters"]) == 2
        assert result["auto_matched"] == 0

    @pytest.mark.asyncio
    async def test_declared_mapping_cannot_merge_disagreeing_values(self) -> None:
        """The mapping aligns KEYS, it does not fabricate agreement: with the
        name/postal/registration values all different, nothing auto-merges."""
        records = _records()
        records[1]["legal_name"] = "ANOTHER ENTITY AS"
        records[1]["postal_code"] = "4321"
        records[1]["city"] = "BERGEN"
        records[1]["reg_authority_entity_id"] = "800000002"
        result = await resolve_entities_impl(
            entity_type="company", records=records, field_mapping=dict(_DECLARED_MAPPING)
        )
        assert result["auto_matched"] == 0

    @pytest.mark.asyncio
    async def test_identifier_format_noise_does_not_break_the_merge(self) -> None:
        """MEASURED on the real suite (spool of 20261201-1229_00ea57b): the
        registration number agrees up to separators on 5052/5052 true cross
        pairs ("810 392 312" vs "810392312"), but agreed under the engine's
        _normalize on only 548 — so identifier spacing must not read as a
        value disagreement (neither in the score nor in D5's
        disagreeing-number guard)."""
        records = _records()
        records[1]["reg_authority_entity_id"] = "916 000 001"  # same number, spaced
        result = await resolve_entities_impl(
            entity_type="company", records=records, field_mapping=dict(_DECLARED_MAPPING)
        )
        assert result["auto_matched"] == 1

    @pytest.mark.asyncio
    async def test_mapping_scoped_to_shared_slots_leaves_others_raw(self) -> None:
        """A partial mapping (name + registration number alignments only) is
        enough for the pair; the unmapped raw fields (epost, lei, …) take no
        part and can neither help nor hurt."""
        partial = {
            "navn": "name",
            "legal_name": "name",
            "orgnr": "registration_number",
            "reg_authority_entity_id": "registration_number",
        }
        result = await resolve_entities_impl(
            entity_type="company", records=_records(), field_mapping=partial
        )
        assert result["auto_matched"] == 1
