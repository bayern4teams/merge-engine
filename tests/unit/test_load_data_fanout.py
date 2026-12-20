"""FIX-39 at LOAD time: junction fan-out with deterministic ids, the
per-parent fan-out cap FLAGGING (never crashing), withheld values named, and
hierarchy branch rows written through the profile's parent link.

The fake connector below is a faithful in-memory upsert (ON CONFLICT by id:
insert, else update the written columns) so idempotence claims are actually
exercised, not asserted against a MagicMock."""

from __future__ import annotations

from typing import Any

import pytest

from src.mcp_server.tools.load_data import load_data_impl
from src.utils.id_utils import deterministic_uuid

PARENT = "organization"
CHILD = "contact_channel"


class InMemoryDestination:
    def __init__(self, tables: dict[str, dict[str, Any]]):
        self.tables = {name: {"rows": {}, **spec} for name, spec in tables.items()}

    # introspection protocol ---------------------------------------------
    def get_table_schema(self, table: str) -> dict[str, Any]:
        t = self.tables[table]
        return {"columns": list(t["columns"]), "primary_key": t["primary_key"]}

    def get_foreign_keys(self, table: str) -> dict[str, str]:
        return dict(self.tables[table].get("fks", {}))

    def get_unique_constraints(self, table: str) -> list[list[str]]:
        return [list(u) for u in self.tables[table].get("unique", [])]

    def ensure_table(self, table: str) -> bool:
        return True

    # the write path: real upsert semantics ------------------------------
    def load_batch(
        self, table_name: str, records: list[dict], mapping=None, upsert_key: str = "id"
    ):
        table = self.tables[table_name]
        existing_cols = {c["name"] for c in table["columns"]}
        inserted = updated = 0
        for rec in records:
            payload = {k: v for k, v in rec.items() if k in existing_cols}
            key = payload.get(upsert_key) or rec.get("id")
            payload[upsert_key] = key
            if key in table["rows"]:
                # COALESCE-preserve by default (FIX-43): fill nulls only
                cur = table["rows"][key]
                for c, v in payload.items():
                    if v is not None or cur.get(c) is None:
                        cur[c] = v
                updated += 1
            else:
                table["rows"][key] = payload
                inserted += 1
        return {"inserted": inserted, "updated": updated}

    def rows(self, table: str) -> list[dict[str, Any]]:
        return list(self.tables[table]["rows"].values())


def _dest():
    return InMemoryDestination(
        {
            PARENT: {
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "text"},
                    {"name": "name", "type": "text"},
                    {"name": "parent_organization_id", "type": "text"},
                    {"name": "city", "type": "text"},
                ],
                "fks": {"parent_organization_id": PARENT},
            },
            CHILD: {
                "primary_key": "id",
                "columns": [
                    {"name": "id", "type": "text"},
                    {"name": "organization_id", "type": "text"},
                    {"name": "value", "type": "text"},
                ],
                "fks": {"organization_id": PARENT},
                "unique": [],
            },
        }
    )


MAPPING = {
    "name": {"dest_column": "name"},
    "contact": {"dest_column": "value", "dest_table": CHILD, "cardinality": "multi"},
}


def _parent(values):
    return {
        "id": "parent-1",
        "_cluster_id": "parent-1",
        "name": "Acme",
        "_multivalue": {"contact": [{"value": v, "origin": "o1"} for v in values]},
    }


class TestFanOut:
    @pytest.mark.asyncio
    async def test_one_child_row_per_distinct_value(self):
        dest = _dest()
        result = await load_data_impl(
            entity_type=PARENT,
            records=[_parent(["phone-a", "phone-b", "phone-c"])],
            mapping=MAPPING,
            table_name=PARENT,
            connector=dest,
        )
        rows = dest.rows(CHILD)
        assert len(rows) == 3
        assert {r["value"] for r in rows} == {"phone-a", "phone-b", "phone-c"}
        assert all(r["organization_id"] == "parent-1" for r in rows)
        assert result["child_tables"][CHILD]["fan_out"]["parent-1"] == 3

    @pytest.mark.asyncio
    async def test_ids_are_deterministic_and_idempotent(self):
        dest = _dest()
        for _ in range(2):
            await load_data_impl(
                entity_type=PARENT,
                records=[_parent(["phone-a", "phone-b"])],
                mapping=MAPPING,
                table_name=PARENT,
                connector=dest,
            )
        rows = dest.rows(CHILD)
        assert len(rows) == 2  # re-run upserted, did not duplicate
        ids = sorted(r["id"] for r in rows)
        expected = sorted(
            deterministic_uuid("child_row", "parent-1", CHILD, v) for v in ("phone-a", "phone-b")
        )
        assert ids == expected

    @pytest.mark.asyncio
    async def test_cap_trips_with_flag_not_crash(self):
        dest = _dest()
        values = [f"v{i:04d}" for i in range(600)]
        result = await load_data_impl(
            entity_type=PARENT,
            records=[_parent(values)],
            mapping=MAPPING,
            table_name=PARENT,
            connector=dest,
            fan_out_cap=50,
        )
        rows = dest.rows(CHILD)
        assert len(rows) == 50  # cap enforced
        withheld = result["child_tables"][CHILD]["withheld_by_cap"]
        assert withheld["parent-1"]["count"] == 550
        # withheld values are NAMED (owner law: nothing silent)
        assert len(withheld["parent-1"]["values"]) == 550
        assert result["child_tables"][CHILD]["cap_tripped"] is True

    @pytest.mark.asyncio
    async def test_default_cap_is_50(self):
        dest = _dest()
        values = [f"v{i:04d}" for i in range(60)]
        await load_data_impl(
            entity_type=PARENT,
            records=[_parent(values)],
            mapping=MAPPING,
            table_name=PARENT,
            connector=dest,
        )
        assert len(dest.rows(CHILD)) == 50

    @pytest.mark.asyncio
    async def test_non_multi_child_table_keeps_single_row_per_parent(self):
        """Backward compat: without a cardinality tag and without a
        junction+set-shaped signal, today's one-row-per-parent stays."""
        dest = _dest()
        mapping = {"note": {"dest_column": "value", "dest_table": CHILD}}
        rec = {"id": "p9", "_cluster_id": "p9", "note": "just one"}
        await load_data_impl(
            entity_type=PARENT,
            records=[rec],
            mapping=mapping,
            table_name=PARENT,
            connector=dest,
        )
        assert len(dest.rows(CHILD)) == 1

    @pytest.mark.asyncio
    async def test_list_value_in_mapped_field_fans_out(self):
        dest = _dest()
        mapping = {"contact": {"dest_column": "value", "dest_table": CHILD}}
        rec = {"id": "p9", "_cluster_id": "p9", "contact": '["a", "b"]'}
        await load_data_impl(
            entity_type=PARENT,
            records=[rec],
            mapping=mapping,
            table_name=PARENT,
            connector=dest,
            fan_out_cap=50,
        )
        assert len(dest.rows(CHILD)) == 2


class TestHierarchyWrite:
    @pytest.mark.asyncio
    async def test_branch_rows_written_with_parent_link(self):
        dest = _dest()
        rec = {
            "id": "root-1",
            "_cluster_id": "root-1",
            "name": "Acme Retail",
            "city": "Alpha",
            "_hierarchy": {
                "branches": [
                    {"_cluster_id": "b1", "name": "Acme Retail", "city": "Beta"},
                    {"_cluster_id": "b2", "name": "Acme Retail", "city": "Gamma"},
                ]
            },
        }
        result = await load_data_impl(
            entity_type=PARENT,
            records=[rec],
            mapping={"name": {"dest_column": "name"}, "city": {"dest_column": "city"}},
            table_name=PARENT,
            connector=dest,
            parent_link={"table": PARENT, "column": "parent_organization_id"},
        )
        by_id = {r["id"]: r for r in dest.rows(PARENT)}
        assert by_id["b1"]["parent_organization_id"] == "root-1"
        assert by_id["b2"]["city"] == "Gamma"
        assert result["hierarchy"]["branches_written"] == 2

    @pytest.mark.asyncio
    async def test_parent_record_itself_gets_no_parent_link(self):
        dest = _dest()
        rec = {
            "id": "root-1",
            "_cluster_id": "root-1",
            "name": "Acme",
            "_hierarchy": {"branches": [{"_cluster_id": "b1", "name": "Acme"}]},
        }
        await load_data_impl(
            entity_type=PARENT,
            records=[rec],
            mapping={"name": {"dest_column": "name"}},
            table_name=PARENT,
            connector=dest,
            parent_link={"table": PARENT, "column": "parent_organization_id"},
        )
        by_id = {r["id"]: r for r in dest.rows(PARENT)}
        assert by_id["root-1"].get("parent_organization_id") is None
        assert by_id["b1"]["parent_organization_id"] == "root-1"
