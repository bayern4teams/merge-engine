"""F6(b): a scoped subject seed must expand along the subject table's own
verified self-FK (company family), not stop at name-matched rows.

Measured harm (docs/BENCH_ISSUES.md I-17, google_v1): the truth set is a
10-company family joined by the self-referential ``parent_company_id`` FK.
The scope plan's subject ``match`` entry seeds ONLY name-matched rows, so
the heuristic reached 2/10 family companies and every dependent row linked
to a non-name-matched family member (the ``audit_log`` rows) was filtered
out. The join graph already keeps the self-edge (build_join_graph
deliberately does not apply the acyclicity rule); nothing in the plan or
the extractor ever walks it.

Fix shape (structural, no vocabulary, no LLM):
  * plan side: a subject ``match`` entry for a table carrying a verified
    graph self-edge gains ``self_links`` (child_column -> parent_column);
  * node side: after the name pass, the extractor takes the transitive
    closure along those self-links in BOTH directions (parents of known
    members and children of known members, to a fixpoint), spools the
    family rows as subject rows, and feeds their key values into
    ``subject_seed_values`` so dependent link-paths fire from the WHOLE
    family.
  * scope stays intact: rows not connected by the self-edge (an
    unrelated company) must NEVER be pulled in by closure.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.mcp_server.tools.plan_scope import plan_scope_impl
from src.orchestrator.nodes.extract_data import extract_data
from src.orchestrator.spool import entity_rows

# ---------------------------------------------------------------- schemas

FAMILY_SCHEMAS: dict[str, Any] = {
    "crm": {
        "tables": [
            {
                "name": "company",
                "full_name": "company",
                "columns": [
                    {"name": "id", "type": "int"},
                    {"name": "name", "type": "text"},
                    {"name": "parent_company_id", "type": "int"},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {
                        "column": "parent_company_id",
                        "ref_table": "company",
                        "ref_column": "id",
                    }
                ],
            },
            {
                "name": "audit_log",
                "full_name": "audit_log",
                "columns": [
                    {"name": "id", "type": "int"},
                    {"name": "company_id", "type": "int"},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {"column": "company_id", "ref_table": "company", "ref_column": "id"}
                ],
            },
        ]
    }
}

FLAT_SCHEMAS: dict[str, Any] = {
    "crm": {
        "tables": [
            {
                "name": "company",
                "full_name": "company",
                "columns": [{"name": "id", "type": "int"}, {"name": "name", "type": "text"}],
                "primary_key": ["id"],
                "foreign_keys": [],
            },
            {
                "name": "audit_log",
                "full_name": "audit_log",
                "columns": [
                    {"name": "id", "type": "int"},
                    {"name": "company_id", "type": "int"},
                ],
                "primary_key": ["id"],
                "foreign_keys": [
                    {"column": "company_id", "ref_table": "company", "ref_column": "id"}
                ],
            },
        ]
    }
}

TARGETS = ["company", "audit_log"]


class _BoomClient:
    def __init__(self, *_a: Any, **_k: Any):
        pass

    async def call_json(self, *_a: Any, **_k: Any):
        raise TimeoutError("forced scope-LLM timeout")


@pytest.fixture
def no_est_rows(monkeypatch):
    import src.mcp_server.tools.plan_scope as ps

    async def _noop(self=None):
        return None

    monkeypatch.setattr(ps, "_annotate_est_rows", _noop, raising=False)


# ------------------------------------------------------------ plan side


class TestPlanMarksSelfLinks:
    """The plan must tell the extractor which verified self-edges the
    subject table carries — the graph already has them; only the plan's
    subject match entry ever dropped them."""

    async def _plan(self, schemas, monkeypatch, no_est_rows):
        monkeypatch.setattr("src.llm.LLMClient", _BoomClient, raising=False)
        res = await plan_scope_impl(
            subject="Alpha Holdings",
            subject_entity="company",
            target_entities=TARGETS,
            schemas=schemas,
            llm_config={"model": "x"},
            origins=[],
        )
        return res["scope_plan"]

    @pytest.mark.asyncio
    async def test_subject_match_entry_carries_self_links(self, monkeypatch, no_est_rows):
        plan = await self._plan(FAMILY_SCHEMAS, monkeypatch, no_est_rows)
        entries = plan["entities"]["company"]
        match_entries = [e for e in entries if e.get("mode") == "match"]
        assert match_entries, "subject must keep its name-match entry"
        self_links = match_entries[0].get("self_links")
        assert self_links == [{"child_column": "parent_company_id", "parent_column": "id"}], (
            "the verified self-FK must be surfaced on the subject entry"
        )

    @pytest.mark.asyncio
    async def test_dependent_link_entry_still_present(self, monkeypatch, no_est_rows):
        plan = await self._plan(FAMILY_SCHEMAS, monkeypatch, no_est_rows)
        audit = plan["entities"]["audit_log"]
        assert any(e.get("mode") == "link_path" for e in audit), (
            "self-link work must not disturb the dependent link-path"
        )

    @pytest.mark.asyncio
    async def test_table_without_self_edge_gets_no_self_links(self, monkeypatch, no_est_rows):
        plan = await self._plan(FLAT_SCHEMAS, monkeypatch, no_est_rows)
        for e in plan["entities"]["company"]:
            assert not e.get("self_links"), "no self-edge -> no self_links key"


# ------------------------------------------------------------ node side


COMPANY_ROWS = [
    # name-matched seeds (the 2/10 the live run measured):
    {"id": 0, "name": "HoldCo Alpha Holdings", "parent_company_id": None},
    {"id": 1, "name": "Alpha Holdings Group", "parent_company_id": 0},
    # family by self-FK only, child direction:
    {"id": 2, "name": "Beta Logistics", "parent_company_id": 1},
    {"id": 3, "name": "Gamma Media", "parent_company_id": 1},
    # family by self-FK only, deeper child chain:
    {"id": 4, "name": "Delta Labs", "parent_company_id": 2},
    # family by self-FK only, ancestor of a seed:
    {"id": 5, "name": "Umbrella Trust", "parent_company_id": None},
    {"id": 6, "name": "Alpha Holdings Capital", "parent_company_id": 5},
    # NOT family: unconnected row — scoping must never pull it in.
    {"id": 99, "name": "Zeta Unrelated", "parent_company_id": None},
]
# id 6 is name-matched too ("Alpha Holdings" is a substring) and its parent
# 5 pulls in via the ancestor direction; ids 2,3,4 only ever arrive via the
# child direction. Expected family closure from seeds {0,1,6}: 0,1,2,3,4,5,6.

AUDIT_ROWS = [
    {"id": 101, "company_id": 3},  # audit for a CHILD-only family member
    {"id": 102, "company_id": 4},  # audit for the deep grandchild
    {"id": 103, "company_id": 99},  # audit for the unrelated company
]

TABLES = {"company": COMPANY_ROWS, "audit_log": AUDIT_ROWS}


def _fake_impl(
    origin_config,
    table_name,
    columns,
    batch_size=1000,
    cursor=None,
    watermark=None,
    pk_columns=None,
    filter=None,
    **_kw,
):
    """In-memory stand-in for extract_data_impl honouring ilike/in filters."""
    rows = TABLES[table_name.split(".")[-1]]
    out = []
    for row in rows:
        if filter:
            skip = False
            for col, cond in filter.items():
                op, want = cond.get("op"), cond.get("value")
                got = row.get(col)
                if op == "ilike" and (got is None or str(want).lower() not in str(got).lower()):
                    skip = True
                if op == "in" and got not in want:
                    skip = True
            if skip:
                continue
        if columns and columns != ["*"]:
            out.append({c: row.get(c) for c in columns if c in row})
        else:
            out.append(dict(row))
    return {"rows": out, "next_cursor": None}


@pytest.fixture(autouse=True)
def _spool_isolation(tmp_path, monkeypatch):
    import src.orchestrator.spool as spool_mod

    monkeypatch.setattr(spool_mod, "SPOOL_DIR", tmp_path / "spool")
    return


def _family_state(run_id: str, self_links: list[dict[str, str]] | None) -> dict[str, Any]:
    subject_entry: dict[str, Any] = {
        "origin_id": "crm",
        "table": "company",
        "mode": "match",
        "columns": ["name"],
        "enabled": True,
        "reason": "test",
    }
    if self_links is not None:
        subject_entry["self_links"] = self_links
    return {
        "run_id": run_id,
        "user_request": "everything about Alpha Holdings",
        "merge_scope": {"active": True, "subject": "Alpha Holdings"},
        "scope_plan": {
            "subject": "Alpha Holdings",
            "subject_entity": "company",
            "entities": {
                "company": [subject_entry],
                "audit_log": [
                    {
                        "origin_id": "crm",
                        "table": "audit_log",
                        "mode": "link_path",
                        "path": [
                            {
                                "from_table": "company",
                                "from_column": "id",
                                "to_table": "audit_log",
                                "to_column": "company_id",
                            }
                        ],
                        "hops": 1,
                        "confidence": "declared",
                        "enabled": True,
                        "link_entity": "company",
                        "reason": "test",
                    }
                ],
            },
        },
        "target_entities": ["company", "audit_log"],
        "extraction_order": ["company", "audit_log"],
        "dependency_tree": {"audit_log": ["company"]},
        "schemas": FAMILY_SCHEMAS,
        "origins": [{"id": "crm", "type": "postgres"}],
        "extracted_data": {},
        "errors": [],
        "extraction_config": {"default_batch_size": 100},
    }


class TestSubjectFamilyClosure:
    @pytest.mark.asyncio
    async def test_family_rows_spooled_and_dependents_fire_from_them(self):
        state = _family_state(
            "f6b-family", [{"child_column": "parent_company_id", "parent_column": "id"}]
        )
        impl = AsyncMock(side_effect=lambda **kw: _fake_impl(**kw))
        with patch("src.orchestrator.nodes.extract_data.extract_data_impl", impl):
            result = await extract_data(state)
        assert not result["errors"], result["errors"]
        companies = {r["id"] for r in entity_rows(result, "company")}
        assert companies == {0, 1, 2, 3, 4, 5, 6}, (
            "family closure must reach child direction, ancestor direction, "
            "and deep child chains — and nothing else"
        )
        audits = {r["company_id"] for r in entity_rows(result, "audit_log")}
        assert audits == {3, 4}, (
            "dependent link-paths must fire from the WHOLE family seed set; "
            "the unrelated company's audit row must stay out of scope"
        )

    @pytest.mark.asyncio
    async def test_no_self_links_means_today_behaviour(self):
        """A plan entry without self_links is untouched: name-pass only."""
        state = _family_state("f6b-flat", None)
        impl = AsyncMock(side_effect=lambda **kw: _fake_impl(**kw))
        with patch("src.orchestrator.nodes.extract_data.extract_data_impl", impl):
            result = await extract_data(state)
        companies = {r["id"] for r in entity_rows(result, "company")}
        assert companies == {0, 1, 6}, "no self_links -> no closure (scope unchanged)"
        assert entity_rows(result, "audit_log") == []

    @pytest.mark.asyncio
    async def test_closure_failure_is_loud_not_silent(self):
        """A failing closure query must surface as an error, not a
        silently-thin family (same rule as every scoped skip)."""
        state = _family_state(
            "f6b-boom", [{"child_column": "parent_company_id", "parent_column": "id"}]
        )
        calls = {"n": 0}

        async def impl(**kw):
            calls["n"] += 1
            if calls["n"] > 1:  # name pass ok; first closure query blows up
                raise RuntimeError("forced closure failure")
            return _fake_impl(**kw)

        with patch(
            "src.orchestrator.nodes.extract_data.extract_data_impl", AsyncMock(side_effect=impl)
        ):
            result = await extract_data(state)
        assert result["errors"], "a failed family closure must be reported loudly"
