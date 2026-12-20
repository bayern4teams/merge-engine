"""Mapping-slice acceptance tests (FIX-19..FIX-24, FIX-28, FIX-51) — wave 2026-12.

Mirrors the FIXER_patch_subject_prefix_strip.md acceptance pins:

* FIX-19  subject-prefix strip: company_experience -> experience and
          company_industry -> company_classification, org_founders leak
          guard intact, fail-loud on unresolvable concepts (no empty stub).
* FIX-20  D-9 id-space separation: id-named non-FK destination endpoints are
          out of the LLM candidate space; own origin ids never map;
          introspected FK columns are annotated pipeline-managed links and
          their cross-table child values are rewritten through the entity map.
* FIX-21  G-10 enum awareness: guard allows only domain-confirmed values
          onto enum columns; boolean-into-enum always refused; the LLM
          prompt shows the domain.
* FIX-22  G-14 NOT NULL coverage: a required column nobody mapped is a loud
          named refusal before the batch touches the DB (profile constants
          are the owner-side fix; inventing defaults stays forbidden).
* FIX-23  G-13 view filter: destination get_table_schema answers BASE TABLE
          only — a VIEW gets no writable column list.
* FIX-24  ghost-row fan-out guard: parent-payload copies onto a sibling
          table (company.summary -> experience.summary) refused at map
          validation AND at the load guard (independent backstops).
* FIX-28  supertype/history/fact tables excluded from mapping candidates.
* FIX-51  the reusable strip reaches the ER naming path (_table_for_type).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mcp_server.tools.dest_family import provisioned_tables
from src.mcp_server.tools.load_data import _missing_required_columns, _write_child_rows
from src.mcp_server.tools.map_fields import (
    _enum_domain_check,
    _is_id_family_column,
    _origin_own_id_field,
    configure_concept_matcher,
    map_fields_impl,
)
from src.orchestrator.er_hooks import _table_for_type
from src.orchestrator.utils.entity_aliases import (
    concept_matches,
    dest_resolution_variants,
    dest_resolution_variants_auto,
    resolve_dest_table_seq,
    subject_prefix_strip,
)

# The orchestrator node injects the concept matcher into the tool layer at
# import (arch rule: tools must not import upward); mirror that wiring here.
configure_concept_matcher(concept_matches)

MOBIN_V8 = [
    "company",
    "person",
    "experience",
    "company_classification",
    "classification",
    "entity",
    "entity_history",
    "knowledge_fact",
]


# ── FIX-19 ───────────────────────────────────────────────────────────────


class TestFix19SubjectPrefixStrip:
    def test_company_experience_resolves_to_experience(self) -> None:
        resolved = resolve_dest_table_seq(
            dest_resolution_variants("company_experience", "company"), MOBIN_V8
        )
        assert resolved == "experience"

    def test_company_industry_resolves_to_company_classification(self) -> None:
        resolved = resolve_dest_table_seq(
            dest_resolution_variants("company_industry", "company"), MOBIN_V8
        )
        assert resolved == "company_classification"

    def test_strip_is_by_known_construction_only(self) -> None:
        assert subject_prefix_strip("company_experience", "company") == "experience"
        # NOT a blind token-split: a foreign prefix is never stripped.
        assert subject_prefix_strip("person_experience", "company") is None
        assert subject_prefix_strip("experience", "company") is None
        assert subject_prefix_strip("company_experience", None) is None

    def test_org_founders_leak_guard_intact(self) -> None:
        # The pin from the patch proposal: org_founders is itself a founder
        # concept and must never token-match company — unchanged by FIX-19.
        from src.orchestrator.utils.entity_aliases import concept_matches

        assert concept_matches("company", "org_founders") is False
        assert dest_resolution_variants_auto("org_founders") == ["org_founders"]

    def test_variants_auto_requires_recognised_subject_prefix(self) -> None:
        assert dest_resolution_variants_auto("company_experience") == [
            "company_experience",
            "experience",
        ]
        # already a recognised compound -> never stripped
        assert dest_resolution_variants_auto("industry_classification") == [
            "industry_classification"
        ]
        # unknown prefix word -> never stripped
        assert dest_resolution_variants_auto("zorg_experience") == ["zorg_experience"]

    def test_company_does_not_leak_onto_company_classification(self) -> None:
        # company_classification joined the INDUSTRY group; the COMPANY
        # concept must still resolve to `company`, not the taxonomy table.
        from src.orchestrator.utils.entity_aliases import resolve_dest_table

        assert resolve_dest_table("company", MOBIN_V8) == "company"

    @pytest.mark.asyncio
    async def test_unresolvable_concept_fails_loud_no_empty_stub(self) -> None:
        from src.orchestrator.nodes.map_fields_node import map_fields

        connector = MagicMock()
        connector.list_tables = MagicMock(return_value=["company", "finance"])
        connector.get_table_schema = MagicMock(
            return_value={"columns": [{"name": "name", "type": "VARCHAR"}], "primary_key": "id"}
        )
        connector.get_foreign_keys = MagicMock(return_value={})
        state = {
            "target_entities": ["company_investor"],
            "unified_entities": {"company_investor": [{"name": "Acme Ventures"}]},
            "destination": {"type": "postgresql", "schema": "public"},
            "merge_scope": {"active": True, "subject": "Acme", "scope_type": "company"},
            "field_mappings": {},
        }
        with (
            patch(
                "src.mcp_server.tools.load_data._get_destination_connector",
                return_value=connector,
            ),
            patch(
                "src.orchestrator.nodes.map_fields_node.map_fields_impl",
                new=AsyncMock(),
            ) as impl_mock,
        ):
            result = await map_fields(state)
        impl_mock.assert_not_awaited()  # no empty stub was ever sent
        unmapped = result["unmapped_fields"]["company_investor"]
        assert unmapped
        assert all("out of contract" in u["reason"] for u in unmapped)
        assert result["field_mappings"]["company_investor"] == {}


# ── FIX-51 ───────────────────────────────────────────────────────────────


class TestFix51DependencyNaming:
    def test_er_table_for_type_applies_the_strip(self) -> None:
        connector = MagicMock(spec=["list_tables"])
        connector.list_tables = MagicMock(return_value=MOBIN_V8)
        assert _table_for_type(connector, "company_experience") == "experience"

    def test_er_table_for_type_plain_concept_unchanged(self) -> None:
        connector = MagicMock(spec=["list_tables"])
        connector.list_tables = MagicMock(return_value=MOBIN_V8)
        assert _table_for_type(connector, "company") == "company"


# ── FIX-20 ───────────────────────────────────────────────────────────────


class TestFix20IdSpaceSeparation:
    def test_is_id_family_column(self) -> None:
        for name in ("id", "company_id", "source_entity_id", "companyID", "parentGuid"):
            assert _is_id_family_column(name), name
        for name in ("name", "summary", "website", "uuidish", "paid"):
            assert not _is_id_family_column(name), name

    def test_origin_own_id_detection(self) -> None:
        assert _origin_own_id_field("companyID", "company")
        assert _origin_own_id_field("companies_id", "company")
        assert not _origin_own_id_field("industry_id", "company")  # cross-reference
        assert not _origin_own_id_field("name", "company")

    @pytest.mark.asyncio
    async def test_id_named_non_fk_endpoints_excluded_and_own_id_unmapped(self) -> None:
        result = await map_fields_impl(
            entity_type="relation_ship_type",
            unified_schema={
                "relationShipID": {"type": "str", "sample_values": ["a3f9c2b1d4e5f607"]},
                "note_label": {"type": "str", "sample_value": "press"},
            },
            destination_schema={
                "table": "relation_ship",
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "UUID"},
                    {"name": "source_entity_id", "type": "UUID"},
                    {"name": "target_entity_id", "type": "UUID"},
                    {"name": "description", "type": "TEXT"},
                ],
                "foreign_keys": {},
            },
            family_schemas=[
                {
                    "table": "relation_ship_link",
                    "columns": [{"name": "ship_id", "type": "UUID"}],
                    "foreign_keys": {"ship_id": "relation_ship"},
                }
            ],
        )
        mapped_cols = {m["dest_column"] for m in result["field_mapping"].values()}
        assert "source_entity_id" not in mapped_cols
        assert "target_entity_id" not in mapped_cols
        own = next(u for u in result["unmapped_fields"] if u["field"] == "relationShipID")
        assert "origin id" in own["reason"]

    @pytest.mark.asyncio
    async def test_fk_mapping_annotated_as_pipeline_managed(self) -> None:
        result = await map_fields_impl(
            entity_type="company",
            unified_schema={"industry_id": {"type": "str", "sample_values": ["ind-1"]}},
            destination_schema={
                "table": "company",
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "UUID"},
                    {"name": "name", "type": "TEXT"},
                    {"name": "industry_id", "type": "UUID"},
                ],
                "foreign_keys": {"industry_id": "industry"},
            },
        )
        entry = result["field_mapping"].get("industry_id")
        assert entry is not None
        assert entry["dest_column"] == "industry_id"
        assert entry.get("pipeline_managed_link") == "industry"

    def test_child_fk_values_translated_via_entity_map(self) -> None:
        connector = MagicMock()
        connector.get_foreign_keys = MagicMock(
            side_effect=lambda t: (
                {"company_id": "company", "person_id": "person"} if t == "experience" else {}
            )
        )

        def _schema(table: str) -> dict[str, Any]:
            if table == "person":  # the PRIMARY table's own columns
                return {"columns": [{"name": "full_name", "type": "TEXT"}], "primary_key": "id"}
            return {
                "columns": [
                    {"name": "role", "type": "TEXT"},
                    {"name": "company_id", "type": "UUID"},
                ],
                "primary_key": "id",
            }

        connector.get_table_schema = MagicMock(side_effect=_schema)
        connector.ensure_table = MagicMock(return_value=False)
        connector.load_batch = MagicMock(return_value={"inserted": 1, "updated": 0})
        _align = "src.mcp_server.tools.load_data._resolve_upsert_key"
        with patch(_align, return_value="id"):
            results = _write_child_rows(
                connector=connector,
                primary_table="person",
                source_records=[{"companyOrigin": "a3f9c2b1", "role": "CEO"}],
                transformed_parent_records=[{"id": "dest-person-1"}],
                mapping_by_table={
                    "experience": {
                        "role": {"dest_column": "role"},
                        "companyOrigin": {"dest_column": "company_id"},
                    }
                },
                cluster_lookup_for_table={"company": {"a3f9c2b1": "dest-company-9"}},
            )
        assert "experience" in results
        assert results["experience"]["inserted"] == 1
        child_records = connector.load_batch.call_args.kwargs["records"]
        assert child_records[0]["company_id"] == "dest-company-9"


# ── FIX-21 ───────────────────────────────────────────────────────────────


class TestFix21EnumAwareness:
    ENUM_COL = {
        "name": "ownership_type",
        "type": "USER-DEFINED",
        "udt_name": "ownership_enum",
        "enum_values": ["private", "public_company", "state_owned"],
    }

    def test_boolean_into_enum_forbidden(self) -> None:
        bad, reason = _enum_domain_check([True, False], self.ENUM_COL)
        assert bad
        assert "boolean" in reason

    def test_out_of_domain_value_refused(self) -> None:
        bad, reason = _enum_domain_check(["nonprofit"], self.ENUM_COL)
        assert bad
        assert "outside the enum domain" in reason

    def test_domain_confirmed_value_allowed(self) -> None:
        bad, _ = _enum_domain_check(["private", "state_owned"], self.ENUM_COL)
        assert not bad

    def test_unknown_domain_still_refuses_boolean_only(self) -> None:
        col = {"name": "x", "type": "USER-DEFINED"}
        bad, _ = _enum_domain_check([True], col)
        assert bad
        bad, _ = _enum_domain_check(["anything"], col)
        assert not bad

    @pytest.mark.asyncio
    async def test_mapping_guard_refuses_bool_exact_name_match(self) -> None:
        result = await map_fields_impl(
            entity_type="company",
            unified_schema={
                "ownership_type": {"type": "bool", "sample_values": [True, False]},
            },
            destination_schema={
                "table": "company",
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "UUID"},
                    dict(self.ENUM_COL),
                ],
            },
        )
        assert "ownership_type" not in result["field_mapping"]
        assert any(u["field"] == "ownership_type" for u in result["unmapped_fields"])

    @pytest.mark.asyncio
    async def test_llm_prompt_shows_enum_domain(self) -> None:
        captured: dict[str, str] = {}

        class FakeClient:
            def __init__(self, cfg: Any) -> None:
                pass

            async def call_json(self, system_prompt: str, user_prompt: str) -> dict:
                captured["user"] = user_prompt
                return {"mystery_field": {"action": "skip", "reason": "x"}}

        with patch("src.llm.LLMClient", FakeClient):
            result = await map_fields_impl(
                entity_type="location",
                unified_schema={"mystery_field": {"type": "str", "sample_value": "hq"}},
                destination_schema={
                    "table": "location",
                    "primary_key": "id",
                    "columns": [{"name": "id", "type": "UUID"}, dict(self.ENUM_COL)],
                },
                llm_config={"model": "x"},
            )
        assert "allowed values: private|public_company|state_owned" in captured["user"]
        assert any(u["field"] == "mystery_field" for u in result["unmapped_fields"])


# ── FIX-22 ───────────────────────────────────────────────────────────────


class TestFix22RequiredColumns:
    def test_detects_unmapped_required_columns(self) -> None:
        connector = MagicMock()
        connector.get_table_schema = MagicMock(
            return_value={
                "primary_key": "id",
                "columns": [
                    {"name": "id", "nullable": False, "default": None},
                    {"name": "name", "nullable": True, "default": None},
                    {"name": "location_type", "nullable": False, "default": None},
                    {"name": "created_at", "nullable": False, "default": "now()"},
                ],
            }
        )
        missing = _missing_required_columns(
            connector, "location", [{"id": "x", "name": None}], "id"
        )
        assert missing == ["location_type"]

    def test_connector_without_introspection_degrades(self) -> None:
        assert _missing_required_columns(object(), "t", [{"id": "1"}], "id") == []

    @pytest.mark.asyncio
    async def test_load_refuses_with_named_columns(self) -> None:
        from src.mcp_server.tools.load_data import load_data_impl
        from src.utils.retry import PermanentError

        connector = MagicMock()
        connector.get_table_schema = MagicMock(
            return_value={
                "primary_key": "id",
                "columns": [
                    {"name": "id", "nullable": False, "default": None},
                    {"name": "alias_type", "nullable": False, "default": None},
                ],
            }
        )
        connector.ensure_table = MagicMock(return_value=False)
        connector.get_entity_supertype_chain = MagicMock(return_value=None)
        with pytest.raises(PermanentError, match="alias_type"):
            await load_data_impl(
                entity_type="person_alias",
                records=[{"_cluster_id": "c1", "name": "Acme"}],
                mapping={"name": {"dest_column": "name"}},
                connector=connector,
            )
        connector.load_batch.assert_not_called()


# ── FIX-23 ───────────────────────────────────────────────────────────────


class _RecordingCursor:
    def __init__(self, rows_by_marker: dict[str, Any]) -> None:
        self.rows_by_marker = rows_by_marker
        self.sqls: list[str] = []
        self._last: str = ""

    def execute(self, sql: str, params: Any = None) -> None:
        self.sqls.append(sql)
        self._last = sql

    def fetchone(self) -> Any:
        rows = self.rows_by_marker.get("one", (True,))
        return rows

    def fetchall(self) -> Any:
        if "enumlabel" in self._last:
            return self.rows_by_marker.get("enum", [])
        return self.rows_by_marker.get("all", [])

    def close(self) -> None:
        pass


class TestFix23ViewFilter:
    def _connector(self, rows: dict[str, Any]) -> Any:
        from src.mcp_server.connectors.postgresql_destination import (
            PostgreSQLDestinationConnector,
        )

        conn = PostgreSQLDestinationConnector(
            {
                "host": "h",
                "port": 5433,
                "user": "u",
                "password": "p",
                "database": "d",
                "schema": "v8_company",
            }
        )
        cursor = _RecordingCursor(rows)
        fake_db = MagicMock()
        fake_db.cursor.return_value = cursor
        conn._ensure_connection = MagicMock(return_value=fake_db)
        return conn, cursor

    def test_exists_check_is_base_table_only(self) -> None:
        conn, cursor = self._connector({"one": (False,)})
        result = conn.get_table_schema("person_current_employer")
        assert result == {"columns": [], "primary_key": None}
        exists_sql = next(s for s in cursor.sqls if "SELECT EXISTS" in s)
        assert "table_type = 'BASE TABLE'" in exists_sql

    def test_base_table_columns_carry_udt_default_and_enum(self) -> None:
        conn, _ = self._connector(
            {
                "one": (True,),
                "all": [
                    ("id", "uuid", "NO", None, "uuid", None),
                    (
                        "location_type",
                        "USER-DEFINED",
                        "NO",
                        None,
                        "location_type_enum",
                        None,
                    ),
                ],
                "enum": [("office",), ("hq",)],
            }
        )
        conn.get_enum_values = MagicMock(return_value=["office", "hq"])
        schema = conn.get_table_schema("location")
        cols = {c["name"]: c for c in schema["columns"]}
        assert cols["location_type"]["enum_values"] == ["office", "hq"]
        assert cols["location_type"]["udt_name"] == "location_type_enum"
        assert cols["id"]["default"] is None


# ── FIX-24 ───────────────────────────────────────────────────────────────


class TestFix24GhostRowGuard:
    @pytest.mark.asyncio
    async def test_map_side_refuses_sibling_copy_of_parent_column(self) -> None:
        result = await map_fields_impl(
            entity_type="company",
            unified_schema={"summary": {"type": "str", "sample_value": "tagline"}},
            destination_schema={
                "table": "company",
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "UUID"},
                    {"name": "summary", "type": "TEXT"},
                ],
            },
            family_schemas=[
                {
                    "table": "experience",
                    "columns": [{"name": "summary", "type": "TEXT"}],
                    "foreign_keys": {"person_id": "person"},
                }
            ],
        )
        # stays on the parent's own column, never copied into the sibling
        entry = result["field_mapping"].get("summary")
        assert entry is None or entry["dest_table"] == "company"

    @pytest.mark.asyncio
    async def test_llm_decision_to_ghost_is_ignored(self) -> None:
        from src.mcp_server.tools.map_fields import _apply_llm_decision

        dest_candidates = {
            ("company", "id"): {"name": "id", "type": "UUID"},
            ("experience", "summary"): {"name": "summary", "type": "TEXT"},
        }
        field_mapping: dict[str, Any] = {}
        unmapped: list[dict[str, Any]] = []
        applied = _apply_llm_decision(
            "summary",
            {"action": "map", "dest_column": "experience.summary"},
            dest_candidates,
            set(),
            {"summary": {"type": "str", "sample_value": "tagline"}},
            field_mapping,
            unmapped,
            primary_table="company",
            primary_col_names={"summary"},
        )
        assert applied is False
        assert field_mapping == {}

    def test_load_guard_drops_ghost_copy(self) -> None:
        connector = MagicMock()
        connector.get_foreign_keys = MagicMock(
            side_effect=lambda t: {"company_id": "company"} if t == "experience" else {}
        )
        connector.get_table_schema = MagicMock(
            side_effect=lambda t: {
                "columns": [{"name": "summary", "type": "TEXT"}],
                "primary_key": "id",
            }
        )
        connector.ensure_table = MagicMock(return_value=False)
        connector.load_batch = MagicMock(return_value={"inserted": 1, "updated": 0})
        with patch("src.mcp_server.tools.load_data._resolve_upsert_key", return_value="id"):
            results = _write_child_rows(
                connector=connector,
                primary_table="company",
                source_records=[{"summary": "BigCo tagline"}],
                transformed_parent_records=[{"id": "dest-company-1"}],
                mapping_by_table={"experience": {"summary": {"dest_column": "summary"}}},
            )
        assert results["experience"]["inserted"] == 0
        assert results["experience"]["dropped_fields"] == ["summary"]
        connector.load_batch.assert_not_called()


# ── FIX-28 ───────────────────────────────────────────────────────────────


class TestFix28ProvisionedTables:
    def _connector(self, chains: dict[str, Any], pk_fks: dict[str, Any]) -> MagicMock:
        conn = MagicMock()
        conn.list_tables = MagicMock(return_value=MOBIN_V8)
        conn.get_entity_supertype_chain = MagicMock(side_effect=lambda t: chains.get(t))
        conn.get_table_schema = MagicMock(
            side_effect=lambda t: {
                "columns": [],
                "primary_key": "item_id" if t == "knowledge_fact" else "id",
            }
        )
        conn.get_foreign_keys = MagicMock(
            side_effect=lambda t: {"item_id": "knowledge_item"} if t == "knowledge_fact" else {}
        )
        return conn

    def test_excludes_supertype_history_and_fact_tables(self) -> None:
        conn = self._connector({"company": ["entity"], "entity": None}, {})
        provisioned = provisioned_tables(conn)
        assert "entity" in provisioned  # supertype ancestor of company
        assert "entity_history" in provisioned  # history mirror of entity
        assert "knowledge_fact" in provisioned  # row identity is an FK
        assert "experience" not in provisioned
        assert "company" not in provisioned

    def test_plain_connector_degrades_to_empty(self) -> None:
        class Bare:
            pass

        assert provisioned_tables(Bare(), ["company"]) == set()

    @pytest.mark.asyncio
    async def test_map_node_candidate_list_excludes_provisioned(self) -> None:
        from src.orchestrator.nodes.map_fields_node import map_fields

        connector = MagicMock()
        connector.list_tables = MagicMock(return_value=MOBIN_V8)

        def schema_for(table: str) -> dict[str, Any]:
            if table == "entity_history":
                return {
                    "columns": [{"name": "entity_id", "type": "UUID"}],
                    "primary_key": "entity_id",
                }
            return {"columns": [{"name": "name", "type": "TEXT"}], "primary_key": "id"}

        connector.get_table_schema = MagicMock(side_effect=schema_for)
        connector.get_foreign_keys = MagicMock(
            side_effect=lambda t: {"entity_id": "knowledge_item"} if t == "entity_history" else {}
        )
        connector.get_entity_supertype_chain = MagicMock(
            side_effect=lambda t: ["entity"] if t == "company" else None
        )
        state = {
            "target_entities": ["entity"],
            "unified_entities": {"entity": [{"name": "x"}]},
            "destination": {"type": "postgresql", "schema": "public"},
            "merge_scope": {"active": False, "subject": "", "scope_type": ""},
            "field_mappings": {},
        }
        with (
            patch(
                "src.mcp_server.tools.load_data._get_destination_connector",
                return_value=connector,
            ),
            patch(
                "src.orchestrator.nodes.map_fields_node.map_fields_impl",
                new=AsyncMock(),
            ),
        ):
            result = await map_fields(state)
        # `entity` (provisioned) is no longer a resolvable candidate -> the
        # concept fails loudly instead of silently mapping onto it.
        assert result["field_mappings"]["entity"] == {}
        assert result["unmapped_fields"]["entity"]
