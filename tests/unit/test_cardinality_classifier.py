"""FIX-38: the field-cardinality classifier (DESIGN_field_cardinality.md §1).

The classifier is deterministic, LLM-free, and its cardinal rule is the
owner law: when the destination's constraints cannot be read, it NEVER
guesses multi — it defaults to single and raises a loud, named flag.
"""

from __future__ import annotations

import logging
from typing import Any

from src.mcp_server.tools.cardinality import (
    classify_field,
    junction_set,
    normalize_value,
    scalar_limit,
    self_parent,
)


class FakeConnector:
    """Duck-typed destination: tables as {columns, primary_key, fks, unique}.

    ``support_unique=False`` reproduces the constraint-unknown world the
    design says must NEVER be guessed (a connector without
    get_unique_constraints)."""

    def __init__(self, tables: dict[str, dict[str, Any]], support_unique: bool = True):
        self._tables = tables
        if not support_unique:
            # remove the capability entirely, exactly like an older connector
            self.get_unique_constraints = None  # type: ignore[assignment]  # C5: reason=test double stubs out a DB-API introspection method; approved=owner (fix-wave 2026-12), 2026-12-20; review=2027-12-20

    def get_table_schema(self, table: str) -> dict[str, Any]:
        t = self._tables.get(table, {})
        return {
            "columns": [
                {
                    "name": c["name"],
                    "type": c.get("type", "text"),
                    "nullable": c.get("nullable", True),
                    "length": c.get("length"),
                }
                for c in t.get("columns", [])
            ],
            "primary_key": t.get("primary_key"),
        }

    def get_foreign_keys(self, table: str) -> dict[str, str]:
        return dict(self._tables.get(table, {}).get("fks", {}))

    def get_unique_constraints(self, table: str) -> list[list[str]]:
        return [list(u) for u in self._tables.get(table, {}).get("unique", [])]


# A destination shaped like a generic junction hub (fictional, no real names).
HUB = {
    "organization": {
        "columns": [
            {"name": "id", "type": "uuid"},
            {"name": "name", "type": "text"},
            {"name": "founded_date", "type": "date"},
            {"name": "description", "type": "text", "length": 4000},
            {"name": "website", "type": "text", "length": 512},
        ],
        "primary_key": "id",
        "fks": {"parent_organization_id": "organization"},
    },
    "contact_channel": {
        "columns": [
            {"name": "id", "type": "uuid"},
            {"name": "organization_id", "type": "uuid"},
            {"name": "channel_type", "type": "text"},
            {"name": "value", "type": "text"},
        ],
        "primary_key": "id",
        "fks": {"organization_id": "organization"},
        "unique": [],
    },
    "satellite": {
        "columns": [
            {"name": "id", "type": "uuid"},
            {"name": "organization_id", "type": "uuid"},
            {"name": "value", "type": "text"},
        ],
        "primary_key": "id",
        "fks": {"organization_id": "organization"},
        # UNIQUE(parent, value) = "at most one satellite row per parent" => NOT a set home
        "unique": [["organization_id", "value"]],
    },
}


def _profile(**kw):
    return {k: v for k, v in kw.items() if v is not None}


class TestStructurePhase:
    def test_junction_set_true(self):
        assert junction_set(FakeConnector(HUB), "contact_channel", "organization")

    def test_unique_scoped_to_parent_fk_denies_set_home(self):
        assert not junction_set(FakeConnector(HUB), "satellite", "organization")

    def test_no_fk_to_parent_is_not_junction(self):
        assert not junction_set(FakeConnector(HUB), "organization", "contact_channel")

    def test_constraint_unknown_is_not_junction_and_loud(self, caplog):
        conn = FakeConnector(HUB, support_unique=False)
        with caplog.at_level(logging.WARNING):
            decision = classify_field(
                conn,
                parent_table="organization",
                dest_table="contact_channel",
                dest_column="value",
                member_values=[{"contact": f"c{i}"} for i in (1, 2)],
                field="contact",
            )
        assert decision.kind == "single"
        assert any("constraint" in f.lower() or "unknown" in f.lower() for f in decision.flags)
        assert caplog.text  # loud, not silent

    def test_self_parent_detected_structurally(self):
        assert self_parent(FakeConnector(HUB), "organization")
        assert not self_parent(FakeConnector(HUB), "contact_channel")

    def test_scalar_limit_read_from_schema(self):
        assert scalar_limit(FakeConnector(HUB), "organization", "description") == 4000
        assert scalar_limit(FakeConnector(HUB), "organization", "id") is None


class TestDecisionProcedure:
    def _classify(self, conn, field, values, dest_table, dest_column, profile=None):
        return classify_field(
            conn,
            parent_table="organization",
            dest_table=dest_table,
            dest_column=dest_column,
            member_values=[{field: v} for v in values],
            field=field,
            profile=profile,
        )

    def test_profile_declaration_wins(self):
        d = self._classify(
            FakeConnector(HUB),
            "contact",
            ["a", "a", "b"],
            "satellite",
            "value",
            profile=_profile(field_cardinality={"satellite": "multi"}),
        )
        assert d.kind == "multi"
        assert d.signal == "profile"

    def test_junction_plus_set_across_members_is_multi(self):
        d = self._classify(
            FakeConnector(HUB), "contact", ["a", "b", "c"], "contact_channel", "value"
        )
        assert d.kind == "multi"
        assert d.signal == "junction+source"

    def test_list_in_column_is_multi_into_junction(self):
        d = self._classify(
            FakeConnector(HUB), "contact", ["['a','b']", "c"], "contact_channel", "value"
        )
        assert d.kind == "multi"

    def test_measure_field_stays_single_despite_distinct_values(self):
        # founded_date is an identity/measure class (recency chain): many
        # distinct values must NOT turn it into a set — winner + history.
        d = self._classify(
            FakeConnector(HUB),
            "founded_date",
            ["2001", "2002", "2003"],
            "organization",
            "founded_date",
        )
        assert d.kind == "single"

    def test_scalar_home_with_set_shape_flags_and_defaults_single(self):
        d = self._classify(FakeConnector(HUB), "contact", ["a", "b"], "organization", "website")
        assert d.kind == "single"
        assert any("cardinality mismatch" in f or "mismatch" in f for f in d.flags)

    def test_prose_field_with_set_shape_aggregates(self):
        d = self._classify(
            FakeConnector(HUB),
            "description",
            ["text one", "text two"],
            "organization",
            "description",
        )
        assert d.kind == "aggregate"

    def test_union_declaration_reaches_union(self):
        d = self._classify(
            FakeConnector(HUB),
            "description",
            ["t1", "t2"],
            "organization",
            "description",
            profile=_profile(field_cardinality={"organization.description": "union"}),
        )
        assert d.kind == "union"

    def test_default_single_no_flags(self):
        d = self._classify(FakeConnector(HUB), "name", ["same", "same"], "organization", "name")
        assert d.kind == "single"
        assert d.flags == []


class TestNormalization:
    def test_phone_forms_fold(self):
        a = normalize_value("+98 (21) 2222-3333", "phone")
        b = normalize_value("00982122223333", "phone")
        assert a == b

    def test_email_lowercased(self):
        assert normalize_value("Alice@Example.COM", "email") == "alice@example.com"

    def test_url_stripped(self):
        assert normalize_value("https://WWW.Example.com/Path/", "url") == "example.com/path"

    def test_plain_text_whitespace_only(self):
        assert normalize_value("  A   B ", None) == "A B"

    def test_non_string_passes_through_repr(self):
        assert normalize_value(42, None) == "42"
