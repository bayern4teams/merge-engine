"""FIX-43: the re-run overwrite hazard.

`ON CONFLICT DO UPDATE SET col = EXCLUDED.col` over ALL mapped columns
meant a later run could null values an earlier run set. The upsert is now
COALESCE-preserving by default (owner law: unmerged better than merged) and
a column is only overwritten wholesale when the destination profile opts
in. These tests pin the generated SQL and the introspection additions the
cardinality classifier reads."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.mcp_server.connectors.postgresql_destination import (
    PostgreSQLDestinationConnector,
    _conflict_update_clause,
)

DEST_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "user": "u",
    "password": "p",
    "database": "db",
    "schema": "public",
}


@pytest.fixture
def connector():
    with patch("src.mcp_server.connectors.postgresql_destination.psycopg2.connect"):
        c = PostgreSQLDestinationConnector(DEST_CONFIG)
        c._connection = MagicMock()
        c._ensure_connection = MagicMock(return_value=c._connection)
        yield c


class TestConflictClause:
    def test_default_preserves_existing_non_null(self):
        sql = _conflict_update_clause(
            "companies", ["id", "name", "website"], "id", column_policies=None
        )
        # existing value COALESCEd over the incoming one: a NULL from this
        # run can never null out what an earlier run wrote, and a differing
        # non-null value cannot clobber it either (preserve = keep existing)
        assert '"name" = COALESCE("companies"."name", EXCLUDED."name")' in sql
        assert '"website" = COALESCE("companies"."website", EXCLUDED."website")' in sql
        assert '"id" =' not in sql  # the key itself is never updated

    def test_profile_overwrite_column_uses_excluded(self):
        sql = _conflict_update_clause(
            "companies",
            ["id", "name", "website"],
            "id",
            column_policies={"website": "overwrite"},
        )
        assert '"website" = EXCLUDED."website"' in sql
        assert '"name" = COALESCE("companies"."name", EXCLUDED."name")' in sql

    def test_metadata_columns_always_take_the_new_run(self):
        sql = _conflict_update_clause(
            "companies", ["id", "name", "_loaded_at", "_source_ids"], "id", column_policies=None
        )
        assert '"_loaded_at" = EXCLUDED."_loaded_at"' in sql
        assert '"_source_ids" = EXCLUDED."_source_ids"' in sql
        assert '"name" = COALESCE' in sql

    def test_load_batch_emits_the_preserving_clause(self, connector):
        cursor = connector._connection.cursor.return_value
        cursor.fetchone.return_value = (True,)
        connector.get_table_schema = MagicMock(
            return_value={
                "columns": [
                    {"name": "id", "type": "text", "nullable": False},
                    {"name": "name", "type": "text", "nullable": True},
                ],
                "primary_key": "id",
            }
        )
        connector.load_batch("companies", [{"id": "1", "name": "A"}], upsert_key="id")
        sql = cursor.execute.call_args[0][0]
        assert 'COALESCE("companies"."name", EXCLUDED."name")' in sql


class TestIntrospectionAdditions:
    def test_get_unique_constraints(self, connector):
        cursor = connector._connection.cursor.return_value
        cursor.fetchall.return_value = [
            ("uniq_a", ["organization_id", "value"]),
            ("uniq_b", ["email"]),
        ]
        # first EXISTS probe, then the constraint query — return rows for any
        cursor.execute.side_effect = None
        connector._ensure_connection = MagicMock(return_value=connector._connection)
        result = connector.get_unique_constraints("t")
        assert ["organization_id", "value"] in result
        assert ["email"] in result

    def test_get_table_schema_carries_column_length(self, connector):
        calls = []

        class Cur:
            def __init__(self):
                self._results = []

            def execute(self, sql, params=None):
                calls.append(sql)
                if "EXISTS" in sql:
                    self._results = [(True,)]
                elif "columns" in sql and "column_name" in sql:
                    self._results = [("description", "character varying", "YES", "4000")]
                else:
                    self._results = []

            def fetchone(self):
                return self._results.pop(0) if self._results else None

            def fetchall(self):
                out, self._results = self._results, []
                return out

            def close(self):
                pass

        connector._connection.cursor.return_value = Cur()
        schema = connector.get_table_schema("companies")
        col = schema["columns"][0]
        assert col["length"] == 4000

    def test_get_enum_values(self, connector):
        class Cur:
            def __init__(self):
                self._results = [("branch",), ("hq",)]

            def execute(self, sql, params=None):
                pass

            def fetchall(self):
                return self._results

            def close(self):
                pass

        connector._connection.cursor.return_value = Cur()
        assert connector.get_enum_values("location_type") == ["branch", "hq"]
