"""Load/merge-semantics integration on a REAL destination (FIX-39/43).

Uses the local docker test stack (ER_TEST_PG_* ; default 127.0.0.1:5433) in
a throwaway per-session schema — never public, never anything on a remote
host. Skips cleanly when no local stack is up. Proves:

* a 600-value multi-valued parent fans out under the cap: 50 junction rows,
  550 withheld and named, run survives (flag, not crash);
* re-run upsert is COALESCE-preserving: nulls never null out existing
  values and differing values never clobber them unless the profile opts
  the column into overwrite;
* the fan-out ids are stable across runs (idempotent re-run).
"""

from __future__ import annotations

import os
import uuid

import pytest

from src.mcp_server.connectors.postgresql_destination import PostgreSQLDestinationConnector
from src.mcp_server.tools.load_data import load_data_impl

PG = {
    "host": os.environ.get("ER_TEST_PG_HOST", "127.0.0.1"),
    "port": int(os.environ.get("ER_TEST_PG_PORT", "5433")),
    "user": os.environ.get("ER_TEST_PG_USER", "mergetest"),
    "password": os.environ.get("ER_TEST_PG_PASSWORD", "mergetest"),
    "database": os.environ.get("ER_TEST_PG_DB", "merge_itest"),
}

_SCHEMA = f"sem_itest_{uuid.uuid4().hex[:8]}"


def _reachable() -> bool:
    try:
        conn = PostgreSQLDestinationConnector({**PG, "schema": "information_schema"})
        conn.list_tables()
        conn.close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _reachable(),
    reason="local test Postgres not up (docker -p 127.0.0.1:5433 or set ER_TEST_PG_*)",
)


@pytest.fixture(scope="module")
def connector():
    c = PostgreSQLDestinationConnector({**PG, "schema": _SCHEMA})
    c.execute_sql(f'CREATE SCHEMA IF NOT EXISTS "{_SCHEMA}"')
    c.execute_sql(
        f'CREATE TABLE IF NOT EXISTS "{_SCHEMA}".organization ('
        "id TEXT PRIMARY KEY, name TEXT, website TEXT, description TEXT, "
        "parent_organization_id TEXT)"
    )
    c.execute_sql(
        f'CREATE TABLE IF NOT EXISTS "{_SCHEMA}".contact_channel ('
        "id TEXT PRIMARY KEY, organization_id TEXT REFERENCES "
        f'"{_SCHEMA}".organization(id), channel_type TEXT, value TEXT)'
    )
    yield c
    c.execute_sql(f'DROP SCHEMA IF EXISTS "{_SCHEMA}" CASCADE')
    c.close()


def _company_row(connector, id_):
    rows = connector.execute_sql(
        f'SELECT name, website, description FROM "{_SCHEMA}".organization WHERE id = %s', (id_,)
    )
    return rows[0] if rows else None


class TestFanOutAgainstRealPostgres:
    @pytest.mark.asyncio
    async def test_600_value_parent_trips_cap_with_flag_not_crash(self, connector):
        mapping = {
            "name": {"dest_column": "name"},
            "contact": {"dest_column": "value", "dest_table": "contact_channel"},
        }
        rec = {
            "id": "big-parent",
            "_cluster_id": "big-parent",
            "name": "Mega Contact Co",
            "_multivalue": {
                "contact": [{"value": f"c{i:04d}@example.com", "origin": "o1"} for i in range(600)]
            },
        }
        result = await load_data_impl(
            entity_type="organization",
            records=[rec],
            mapping=mapping,
            table_name="organization",
            connector=connector,
            fan_out_cap=50,
        )
        assert result["success"] is True
        count = connector.execute_sql(
            f'SELECT count(*) FROM "{_SCHEMA}".contact_channel WHERE organization_id = %s',
            ("big-parent",),
        )[0][0]
        assert count == 50
        withheld = result["child_tables"]["contact_channel"]["withheld_by_cap"]["big-parent"]
        assert withheld["count"] == 550
        assert len(withheld["values"]) == 550

    @pytest.mark.asyncio
    async def test_second_run_does_not_duplicate_fan_out_rows(self, connector):
        mapping = {
            "name": {"dest_column": "name"},
            "contact": {"dest_column": "value", "dest_table": "contact_channel"},
        }
        rec = {
            "id": "dup-parent",
            "_cluster_id": "dup-parent",
            "name": "Dup Co",
            "_multivalue": {
                "contact": [{"value": f"p{i}", "origin": "o1"} for i in range(3)],
            },
        }
        for _ in range(2):
            await load_data_impl(
                entity_type="organization",
                records=[rec],
                mapping=mapping,
                table_name="organization",
                connector=connector,
            )
        count = connector.execute_sql(
            f'SELECT count(*) FROM "{_SCHEMA}".contact_channel WHERE organization_id = %s',
            ("dup-parent",),
        )[0][0]
        assert count == 3


class TestReRunOverwriteAgainstRealPostgres:
    @pytest.mark.asyncio
    async def test_coalesce_preserving_upsert(self, connector):
        mapping = {
            "name": {"dest_column": "name"},
            "website": {"dest_column": "website"},
            "description": {"dest_column": "description"},
        }
        run1 = {
            "id": "coalesce-1",
            "_cluster_id": "coalesce-1",
            "name": "First Run Name",
            "website": "first.example",
            "description": "first description",
        }
        await load_data_impl(
            entity_type="organization",
            records=[run1],
            mapping=mapping,
            table_name="organization",
            connector=connector,
        )
        run2 = {
            "id": "coalesce-1",
            "_cluster_id": "coalesce-1",
            "name": "Second Run Name",  # differing value: must NOT clobber
            "website": None,  # a later run's NULL must NOT null it out
            "description": "second description",
        }
        await load_data_impl(
            entity_type="organization",
            records=[run2],
            mapping=mapping,
            table_name="organization",
            connector=connector,
        )
        name, website, description = _company_row(connector, "coalesce-1")
        assert name == "First Run Name"
        assert website == "first.example"
        assert description == "first description"

    @pytest.mark.asyncio
    async def test_profile_overwrite_policy_wins_when_declared(self, connector):
        mapping = {"name": {"dest_column": "name"}, "website": {"dest_column": "website"}}

        async def _load(name_value, policies):
            rec = {"id": "ow-1", "_cluster_id": "ow-1", "name": name_value, "website": "w.example"}
            await load_data_impl(
                entity_type="organization",
                records=[rec],
                mapping=mapping,
                table_name="organization",
                connector=connector,
                column_overwrite_policies=policies,
            )

        await _load("Original", None)
        await _load("Overwritten", {"name": "overwrite"})
        name, website, _ = _company_row(connector, "ow-1")
        assert name == "Overwritten"  # profile opted this column in
        assert website == "w.example"

    @pytest.mark.asyncio
    async def test_null_existing_is_filled_by_new_value(self, connector):
        mapping = {"name": {"dest_column": "name"}, "website": {"dest_column": "website"}}
        run1 = {"id": "fill-1", "_cluster_id": "fill-1", "name": "FillCo", "website": None}
        run2 = {
            "id": "fill-1",
            "_cluster_id": "fill-1",
            "name": "FillCo",
            "website": "late.example",
        }
        for rec in (run1, run2):
            await load_data_impl(
                entity_type="organization",
                records=[rec],
                mapping=mapping,
                table_name="organization",
                connector=connector,
            )
        _, website, _ = _company_row(connector, "fill-1")
        assert website == "late.example"  # preserve fills NULLs, it never hoards them
