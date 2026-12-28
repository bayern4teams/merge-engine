"""B4: mapping loaders + the D-7 rule that nothing is trusted unverified."""

from __future__ import annotations

from typing import Any

import pytest

from src.orchestrator.er_mappings import (
    DBIG_EDGE_FIELDS,
    check_conformance,
    from_conformance_report,
    from_dbig_edges,
    from_upload_document,
    verify_mapping,
)
from src.orchestrator.er_service import ErError

UPLOAD = {
    "entity_tables": {
        "companies": {
            "table": "companies",
            "id_column": "id",
            "name_column": "name",
            "domain_column": "domain",
            "fields": {"country": "country"},
        }
    }
}


def _edge(**over: Any) -> dict[str, Any]:
    e: dict[str, Any] = {
        "id": "edge-1",
        "kind": "DECLARES_FK",
        "status": "declared",
        "evidence_tier": "schema",
        "from": "company_contacts",
        "to": "companies",
        "from_source": "s1",
        "from_namespace": "public",
        "to_source": "s1",
        "to_namespace": "public",
        "columns": [["company_id", "id"]],
        "evidence": "declared FK company_contacts.company_id -> companies.id",
    }
    e.update(over)
    return e


def _read_sql_ok(sql: str, params: Any) -> list[Any]:
    if "information_schema.columns" in sql:
        return [("id",), ("name",), ("domain",), ("country",)]
    if "DISTINCT" in sql:
        return [(False,)]  # id unique
    return [(3,)]  # name column has non-null rows


# ── loader 2: upload contract ────────────────────────────────────────────


def test_upload_loader_builds_untrusted_until_verified() -> None:
    m = from_upload_document(UPLOAD, origin="ui")
    assert m.trusted is False, "a mapping is a LEAD until live data says otherwise (D-7)"
    verify_mapping(m, read_sql=_read_sql_ok)
    assert m.trusted is True


def test_upload_loader_rejects_non_identifier_columns() -> None:
    bad = {
        "entity_tables": {
            "companies": {**UPLOAD["entity_tables"]["companies"], "name_column": 'name"; DROP'}
        }
    }
    with pytest.raises(ErError) as raised:
        from_upload_document(bad, origin="ui")
    assert raised.value.code == "VALIDATION_FAILED"


# ── loader 1: conformance = hard refusal with the WHOLE gap list ─────────


def test_conformance_report_is_complete_not_one_error_per_trip() -> None:
    m = from_upload_document(UPLOAD, origin="ui")
    live = {"companies": {"id", "name"}}  # domain + country columns absent
    report = check_conformance(m, required_concepts=("companies", "persons"), live_columns=live)
    assert report["conforms"] is False
    assert report["missing_concepts"] == ["persons"]
    gaps = {(g["role"], g["column"]) for g in report["missing_columns"]}
    assert ("domain_column", "domain") in gaps
    assert ("country", "country") in gaps


def test_conformance_loader_refuses_typed_with_report_attached() -> None:
    with pytest.raises(ErError) as raised:
        from_conformance_report(
            UPLOAD,
            origin="ui",
            required_concepts=("companies",),
            live_columns={"nowhere": {"id", "name"}},
        )
    assert raised.value.code == "CONFORMANCE_FAILED"
    rep = raised.value.fields["report"]
    assert rep["missing_tables"] == [{"concept": "companies", "table": "companies"}]


# ── loader 3: DBIG A1 verbatim; leads only ───────────────────────────────


def test_dbig_loader_accepts_verbatim_a1_shape_and_stays_untrusted() -> None:
    doc = {"snapshot_digest": "d1", "completeness": "full", "relationships": [_edge()]}
    m = from_dbig_edges(doc, origin="dbig")
    assert m.trusted is False
    entry = m.entries["companies"]
    assert entry.id_column == "id"
    assert entry.name_column == "", "name-column detection is OURS, never the catalogue's"
    assert any("lead[companies]" in n for n in m.notes)


def test_dbig_loader_rejects_missing_verbatim_fields() -> None:
    e = _edge()
    del e[DBIG_EDGE_FIELDS[3]]  # drop evidence_tier
    doc = {"snapshot_digest": "d1", "completeness": "full", "relationships": [e]}
    with pytest.raises(ErError) as raised:
        from_dbig_edges(doc, origin="dbig")
    assert "evidence_tier" in str(raised.value.fields["missing"])


def test_dbig_loader_rejects_phantom_kind_and_status() -> None:
    doc = {
        "snapshot_digest": "d1",
        "completeness": "full",
        "relationships": [_edge(kind="SOMETHING_NEW")],
    }
    with pytest.raises(ErError):
        from_dbig_edges(doc, origin="dbig")
    doc2 = {**doc, "relationships": [_edge(status="confirmed")]}  # not in Edge enum
    with pytest.raises(ErError):
        from_dbig_edges(doc2, origin="dbig")


def test_dbig_skips_rejected_edges_without_error() -> None:
    doc = {
        "snapshot_digest": "d1",
        "completeness": "full",
        "relationships": [_edge(status="rejected")],
    }
    m = from_dbig_edges(doc, origin="dbig")
    assert m.entries == {}


# ── D-7 verification failures keep leads as leads ───────────────────────


def _read_sql_dup_id(sql: str, params: Any) -> list[Any]:
    if "information_schema.columns" in sql:
        return [("id",), ("name",), ("domain",), ("country",)]
    if "DISTINCT" in sql:
        return [(True,)]  # duplicate ids
    return [(1,)]


def test_verify_fails_closed_on_non_unique_id() -> None:
    m = from_upload_document(UPLOAD, origin="ui")
    verify_mapping(m, read_sql=_read_sql_dup_id)
    assert m.trusted is False
    assert any("not unique" in n for n in m.notes)


def test_verify_never_runs_sql_against_a_missing_table() -> None:
    seen: list[str] = []

    def read_sql(sql: str, params: Any) -> list[Any]:
        seen.append(sql)
        if "information_schema.columns" in sql:
            return []
        raise AssertionError("SQL ran against a table the schema check already rejected")

    m = from_upload_document(UPLOAD, origin="ui")
    verify_mapping(m, read_sql=read_sql)
    assert m.trusted is False
    assert all("information_schema" in s for s in seen)
