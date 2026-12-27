"""FIX-57 A2: merge_target wire contract — backend acceptance (design §6).

Covers the order-of-battle items that land with the backend slice:
 - per-mode validation identical through the one validator every surface
   shares (the UI/REST/MCP parity matrix arrives with the MCP slice);
 - knob-absent byte-identity: no merge_target => the exact shipped
   subject-first / inert seeds, unchanged;
 - explicit mode => the LLM scope branch is provably dead (the mock LLM
   *lies* about scope and the state proves the contract wins);
 - mode=tables: selection filters post-grouping, unknown selections are a
   typed loud refusal, deselections never reach entity_tables.
Closure (named), deps-gate auto-include and the §4 consistency fixes get
their own tests with their own slices.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError

from src.orchestrator.graph import get_initial_state
from src.orchestrator.nodes.parse_request import parse_request
from src.orchestrator.scope_modes import MergeTarget, validate_merge_target_payload


def _schema(*tables: str) -> dict[str, Any]:
    return {
        "origin_1": {
            "origin_type": "postgresql",
            "tables": [{"name": t, "columns": [{"name": "id"}, {"name": "name"}]} for t in tables],
        }
    }


def _state(**over: Any) -> dict[str, Any]:
    st: dict[str, Any] = {
        "user_request": "merge everything about the acme company",
        "target_entities": [],
        "schemas": _schema("company", "company_contact", "weather_station"),
        "llm_config": {"provider": "openai", "model": "gpt-4o", "api_key": "test_key"},
        "errors": [],
    }
    st.update(over)
    return st


def _llm(scope_type: str = "company", subject: str = "acme") -> MagicMock:
    client = MagicMock()
    client.call_json = AsyncMock(
        return_value={
            "group_names": {
                "company": "company",
                "company_contact": "company",
                "weather_station": "weather_station",
            },
            "explicit_groups": ["company"],
            "subject": subject,
            "scope_type": scope_type,
            "notes": "",
        }
    )
    return client


def _run(state: dict[str, Any], client: MagicMock | None = None) -> dict[str, Any]:
    client = client or _llm()
    prompts = {
        "request_parsing": {
            "system": "Name entity groups. Return only JSON.",
            "human": "Groups: {group_catalog}\nRequest: {user_request}",
        }
    }
    with (
        patch("src.orchestrator.nodes.parse_request.LLMClient", return_value=client),
        patch("src.orchestrator.nodes.parse_request.PROMPT_TEMPLATES", prompts),
    ):
        return asyncio.run(parse_request(dict(state)))


# ── contract validation (shared by every surface) ──────────────────────────


class TestWireContract:
    def test_named_requires_company_name(self) -> None:
        with pytest.raises(ValidationError, match="company_name"):
            validate_merge_target_payload({"mode": "named"})

    def test_tables_requires_nonempty_tables(self) -> None:
        with pytest.raises(ValidationError, match="tables"):
            validate_merge_target_payload({"mode": "tables", "tables": []})

    def test_full_declares_nothing(self) -> None:
        with pytest.raises(ValidationError, match="declares no"):
            validate_merge_target_payload({"mode": "full", "company_name": "acme"})

    def test_valid_payloads_round_trip(self) -> None:
        for payload in (
            {"mode": "named", "company_name": "acme"},
            {"mode": "full"},
            {"mode": "tables", "tables": [{"origin_id": "origin_1", "table": "company"}]},
        ):
            out = validate_merge_target_payload(payload)
            assert out["mode"] == payload["mode"]

    def test_scope_seeds_per_mode(self) -> None:
        named = MergeTarget.model_validate({"mode": "named", "company_name": " acme "})
        assert named.initial_merge_scope() == {
            "active": True,
            "subject": "acme",
            "scope_type": "company",
            "declared": "named",
        }
        full = MergeTarget.model_validate({"mode": "full"})
        assert full.initial_merge_scope() == {
            "active": False,
            "subject": "",
            "scope_type": "none",
            "declared": "full",
        }
        tables = MergeTarget.model_validate(
            {"mode": "tables", "tables": [{"origin_id": "o", "table": "t"}]}
        )
        seed = tables.initial_merge_scope()
        assert seed["declared"] == "tables"
        assert seed["selected_tables"] == [{"origin_id": "o", "table": "t"}]


# ── knob-absent byte-identity (law: absent == exactly today) ───────────────


class TestKnobAbsentByteIdentity:
    def test_initial_state_subject_seed_unchanged(self) -> None:
        st = get_initial_state(
            user_request="x",
            origins=[{"id": "origin_1", "type": "postgresql"}],
            destination={"type": "postgresql"},
            subject="acme",
        )
        assert st["merge_scope"] == {"active": True, "subject": "acme", "scope_type": "company"}
        assert st["merge_target"] is None

    def test_initial_state_no_subject_seed_unchanged(self) -> None:
        st = get_initial_state(
            user_request="x",
            origins=[{"id": "origin_1", "type": "postgresql"}],
            destination={"type": "postgresql"},
        )
        assert st["merge_scope"] == {"active": False, "subject": "", "scope_type": "none"}
        assert st["merge_target"] is None

    def test_parse_request_without_contract_unchanged(self) -> None:
        """No merge_target: LLM scope answer still rules (today's law)."""
        result = _run(_state())
        assert result["merge_scope"]["active"] is True
        assert result["merge_scope"]["subject"] == "acme"
        assert "declared" not in result["merge_scope"]
        # company_contact groups as its own deterministic `contact` entity
        assert sorted(result["target_entities"]) == ["company", "contact", "weather_station"]


# ── explicit mode ⇒ LLM scope branch provably dead ─────────────────────────


class TestLlmScopeBranchDead:
    def _lying_llm(self) -> MagicMock:
        # LLM claims a company scope that the wire contract forbids.
        return _llm(scope_type="company", subject="totally-wrong-name")

    def test_full_suppresses_llm_scope(self) -> None:
        result = _run(
            _state(merge_target={"mode": "full"}),
            client=self._lying_llm(),
        )
        assert result["merge_scope"] == {
            "active": False,
            "subject": "",
            "scope_type": "none",
            "declared": "full",
        }
        # naming still rides the LLM answer (only SCOPE extraction is dead):
        assert "company" in result["target_entities"]

    def test_named_contract_beats_llm_subject(self) -> None:
        result = _run(
            _state(merge_target={"mode": "named", "company_name": "acme-corp"}),
            client=self._lying_llm(),
        )
        assert result["merge_scope"] == {
            "active": True,
            "subject": "acme-corp",
            "scope_type": "company",
            "declared": "named",
        }

    def test_named_matches_subject_first_seed_except_marker(self) -> None:
        seed_contract = MergeTarget.model_validate(
            {"mode": "named", "company_name": "acme"}
        ).initial_merge_scope()
        seed_subject = get_initial_state(
            user_request="x",
            origins=[{"id": "origin_1"}],
            destination={"type": "postgresql"},
            subject="acme",
        )["merge_scope"]
        contract_wo_marker = {k: v for k, v in seed_contract.items() if k != "declared"}
        assert contract_wo_marker == seed_subject

    def test_degraded_llm_still_honours_contract(self) -> None:
        client = MagicMock()
        client.call_json = AsyncMock(side_effect=RuntimeError("llm down"))
        result = _run(
            _state(merge_target={"mode": "named", "company_name": "acme-corp"}), client=client
        )
        assert result["merge_scope"]["subject"] == "acme-corp"
        assert result["merge_scope"]["active"] is True


# ── REST edge (same validator as every surface) ────────────────────────────


class TestRestEdge:
    @pytest.fixture
    def client(self):
        from unittest.mock import patch as _patch

        from fastapi.testclient import TestClient

        from src.api.main import create_api

        mgr = MagicMock()
        mgr.start_workflow.return_value = "wf_mt1"
        with _patch("src.api.main.get_manager", return_value=mgr):
            yield TestClient(create_api()), mgr

    _BODY = {
        "request": "merge",
        "origins": [{"id": "o1", "type": "postgres", "connection": {}}],
        "destination": {"type": "postgresql", "host": "h"},
    }

    def test_invalid_contract_422(self, client) -> None:
        client, mgr = client
        resp = client.post(
            "/api/workflow/start", json={**self._BODY, "merge_target": {"mode": "named"}}
        )
        assert resp.status_code == 422
        assert "company_name" in resp.text
        mgr.start_workflow.assert_not_called()

    def test_subject_and_contract_too_422(self, client) -> None:
        client, mgr = client
        resp = client.post(
            "/api/workflow/start",
            json={
                **self._BODY,
                "subject": "acme",
                "merge_target": {"mode": "named", "company_name": "acme"},
            },
        )
        assert resp.status_code == 422
        assert "not both" in resp.text
        mgr.start_workflow.assert_not_called()

    def test_valid_contract_reaches_the_manager(self, client) -> None:
        client, mgr = client
        resp = client.post(
            "/api/workflow/start",
            json={**self._BODY, "merge_target": {"mode": "full"}},
        )
        assert resp.status_code == 200
        kwargs = mgr.start_workflow.call_args.kwargs
        assert kwargs["merge_target"] == {"mode": "full"}
        assert kwargs["subject"] is None


# ── deps-gate auto-include (ruling O-2) ────────────────────────────────────


def _fk_schemas() -> dict[str, Any]:
    return {
        "origin_1": {
            "origin_type": "postgresql",
            "tables": [
                {"name": "company", "columns": [{"name": "id"}], "foreign_keys": []},
                {
                    "name": "company_contact",
                    "columns": [{"name": "id"}, {"name": "company_id"}],
                    "foreign_keys": [
                        {
                            "column": "company_id",
                            "ref_table": "company",
                            "ref_column": "id",
                        }
                    ],
                },
            ],
        }
    }


def _tables_scope(*tables: tuple[str, str]) -> dict[str, Any]:
    return {
        "active": False,
        "subject": "",
        "scope_type": "none",
        "declared": "tables",
        "selected_tables": [{"origin_id": o, "table": t} for o, t in tables],
    }


class TestDepsAutoInclude:
    def _analyze(self, state: dict[str, Any]) -> dict[str, Any]:
        from src.orchestrator.nodes.analyze_dependencies import analyze_dependencies

        client = MagicMock()
        client.call_json = AsyncMock(side_effect=RuntimeError("offline: deterministic fallback"))
        with (
            patch("src.orchestrator.nodes.analyze_dependencies.LLMClient", return_value=client),
            patch(
                "src.orchestrator.nodes.analyze_dependencies.PROMPT_TEMPLATES",
                {
                    "dependency_analysis": {
                        "system": "s",
                        "human": "{coverage_matrix}",
                    }
                },
            ),
        ):
            return asyncio.run(analyze_dependencies(dict(state)))

    def _base(self) -> dict[str, Any]:
        return {
            "schemas": _fk_schemas(),
            "target_entities": ["contact"],
            "entity_tables": {"contact": [{"origin_id": "origin_1", "table": "company_contact"}]},
            "merge_scope": _tables_scope(("origin_1", "company_contact")),
            "llm_config": {"provider": "openai", "model": "gpt-4o", "api_key": "k"},
            "origins": [{"id": "origin_1", "type": "postgresql"}],
            "table_selection_notes": "",
            "errors": [],
        }

    def test_fk_parent_auto_included_and_labeled(self) -> None:
        result = self._analyze(self._base())
        assert "company" in result["entity_tables"], "dependency parent must be ADDED"
        assert result["scope_auto_included"] == {"company": ["origin_1/company_contact"]}
        assert "auto-included (dependency)" in result["table_selection_notes"]
        assert "company" in result.get("extraction_order", []) or "company" in (
            result.get("dependency_tree") or {}
        )

    def test_no_selection_no_inclusion(self) -> None:
        state = self._base()
        state["merge_scope"] = {"active": False, "subject": "", "scope_type": "none"}
        result = self._analyze(state)
        assert "company" not in result["entity_tables"], "knob-off must not widen scope"
        assert not result["scope_auto_included"]

    def test_selected_parent_not_listed_as_auto(self) -> None:
        state = self._base()
        state["merge_scope"] = _tables_scope(
            ("origin_1", "company_contact"), ("origin_1", "company")
        )
        state["entity_tables"]["company"] = [{"origin_id": "origin_1", "table": "company"}]
        state["target_entities"] = ["contact", "company"]
        result = self._analyze(state)
        assert not result["scope_auto_included"]

    def test_gate_payload_labels_auto_include(self) -> None:
        from src.orchestrator.nodes.human_nodes import _build_deps_interrupt

        payload = _build_deps_interrupt(
            {
                "dependency_tree": {},
                "extraction_order": [],
                "column_dependencies": [],
                "entity_tables": {},
                "schemas": {},
                "scope_auto_included": {"company": ["origin_1/company_contact"]},
            }
        )
        assert payload["data"]["auto_included"] == {"company": ["origin_1/company_contact"]}


# ── final gate: out_of_chosen_scope is an EXCLUSION, never silent ──────────


class TestGateScopeExempt:
    def _gate_state(self) -> dict[str, Any]:
        def ent(
            name: str, mapped: int, unmapped: int
        ) -> tuple[dict[str, Any], list[dict[str, str]]]:
            mappings = {
                f"c{i}": {"dest_column": f"c{i}", "dest_table": name} for i in range(mapped)
            }
            unmapped_fields = [{"field": f"u{i}"} for i in range(unmapped)]
            return mappings, unmapped_fields

        field_mappings, unmapped = {}, {}
        for name, (m, u) in {"company": (8, 2), "contact": (0, 3)}.items():
            field_mappings[name], unmapped[name] = ent(name, m, u)
        return {
            "extracted_data": {},
            "entity_clusters": {},
            "unified_entities": {e: [] for e in field_mappings},
            "field_mappings": field_mappings,
            "unmapped_fields": unmapped,
        }

    def _contract(self) -> list[str]:
        return ["company", "contact"]

    def test_without_marker_contact_violates_coverage(self) -> None:
        from src.orchestrator.nodes.load_data import pre_load_gate

        gate = pre_load_gate(self._gate_state(), contract_tables=self._contract())
        assert gate["would_fail"], "fixture sanity: contact's zero coverage must bite"
        assert "contact" in gate["entities_violating"]["mapping_coverage"]

    def test_auto_included_contact_is_exempt_named_in_payload(self) -> None:
        from src.orchestrator.nodes.load_data import pre_load_gate

        state = self._gate_state()
        state["scope_auto_included"] = {"contact": ["origin_1/company_contact"]}
        gate = pre_load_gate(state, contract_tables=self._contract())
        assert "contact" in gate["coverage_exempt"]
        assert gate["coverage_exempt"]["contact"] == "out_of_chosen_scope"
        assert "contact" not in gate["entities_violating"]["mapping_coverage"]
        assert not gate["would_fail"]


# ── mode=tables ─────────────────────────────────────────────────────────────


class TestTablesMode:
    def test_selection_filters_groups(self) -> None:
        result = _run(
            _state(
                merge_target={
                    "mode": "tables",
                    "tables": [
                        {"origin_id": "origin_1", "table": "company"},
                        {"origin_id": "origin_1", "table": "company_contact"},
                    ],
                }
            ),
            client=_llm(scope_type="none", subject=""),
        )
        assert "failure" not in result, result.get("errors")
        # company_contact is its own deterministic group; both selected
        assert sorted(result["target_entities"]) == ["company", "contact"]
        tables = {e["table"] for entries in result["entity_tables"].values() for e in entries}
        assert tables == {"company", "company_contact"}
        assert "weather_station" not in str(result["entity_tables"])
        assert result["merge_scope"]["declared"] == "tables"
        assert len(result["merge_scope"]["selected_tables"]) == 2

    def test_unknown_table_is_typed_loud_refusal(self) -> None:
        result = _run(
            _state(
                merge_target={
                    "mode": "tables",
                    "tables": [{"origin_id": "origin_1", "table": "no_such_table"}],
                }
            ),
            client=_llm(),
        )
        assert "failure" in result
        assert result["failure"]["disposition"] == "escalate"
        assert "no_such_table" in result["failure"]["error"]
        assert result["errors"]

    def test_deselection_survives_nothing(self) -> None:
        """The weather table must be absent from EVERY entity-tables key —
        alias resurrection has no entry to resurrect into."""
        result = _run(
            _state(
                merge_target={
                    "mode": "tables",
                    "tables": [{"origin_id": "origin_1", "table": "company"}],
                }
            ),
            client=_llm(scope_type="none", subject=""),
        )
        flat = str(result["entity_tables"])
        assert "weather" not in flat


# ---------------------------------------------------------------------------
# Wave A2-3 — named-closure laws (design §3 G-a/G-b/G-c, ruling O-3)
# ---------------------------------------------------------------------------


def _two_route_schema() -> dict:
    """people links to companies TWO verified ways: a direct FK and a 2-hop
    through departments. A person row whose company_id is NULL but whose
    department belongs to the company is reachable ONLY via the direct
    route's complement — the greedy best-route plan would silently miss it
    (G-a)."""
    return {
        "crm": {
            "origin_type": "postgres",
            "tables": [
                {
                    "name": "companies",
                    "full_name": "public.companies",
                    "columns": [{"name": "id"}, {"name": "name"}],
                    "primary_key": ["id"],
                    "foreign_keys": [],
                },
                {
                    "name": "departments",
                    "full_name": "public.departments",
                    "columns": [{"name": "id"}, {"name": "company_id"}],
                    "primary_key": ["id"],
                    "foreign_keys": [
                        {"column": "company_id", "ref_table": "companies", "ref_column": "id"}
                    ],
                },
                {
                    "name": "people",
                    "full_name": "public.people",
                    "columns": [
                        {"name": "person_id"},
                        {"name": "name"},
                        {"name": "company_id"},
                        {"name": "dept_id"},
                    ],
                    "primary_key": ["person_id"],
                    "foreign_keys": [
                        {"column": "company_id", "ref_table": "companies", "ref_column": "id"},
                        {"column": "dept_id", "ref_table": "departments", "ref_column": "id"},
                    ],
                },
            ],
        }
    }


class TestNamedClosureMultiRoute:
    @pytest.mark.asyncio
    async def test_plan_attaches_alternate_verified_routes(self) -> None:
        from src.mcp_server.tools.plan_scope import plan_scope_impl

        out = await plan_scope_impl(
            subject="DISH",
            subject_entity="company",
            target_entities=["company", "person"],
            schemas=_two_route_schema(),
            llm_config=None,
            origins=None,
        )
        person = [e for e in out["scope_plan"]["entities"]["person"] if e["mode"] == "link_path"]
        assert person, "expected a link_path entry for person"
        assert all(len(p["path"]) == 1 for p in person)  # best stays 1-hop
        assert any(p.get("alt_paths") for p in person), (
            "the alternate verified route must ride along (G-a union), not be discarded"
        )

    @pytest.mark.asyncio
    async def test_union_helper_recovers_alt_only_rows(self, monkeypatch) -> None:
        import importlib

        ed = importlib.import_module("src.orchestrator.nodes.extract_data")

        async def fake_resolve(origin_config, path, ids):
            # direct route reaches only p1; the department route reaches p1+p2.
            if len(path) == 1:
                return ["p1"]
            return ["p1", "p2"]

        monkeypatch.setattr(ed, "_resolve_link_path", fake_resolve)
        report: list[str] = []
        direct = [
            {
                "from_table": "companies",
                "from_column": "id",
                "to_table": "people",
                "to_column": "company_id",
            }
        ]
        via_dept = [
            {
                "from_table": "companies",
                "from_column": "id",
                "to_table": "departments",
                "to_column": "company_id",
            },
            {
                "from_table": "departments",
                "from_column": "id",
                "to_table": "people",
                "to_column": "dept_id",
            },
        ]
        keys = await ed._union_link_paths(
            {}, direct, [via_dept], {"id": ["c1"]}, "crm:people", report
        )
        assert keys == ["p1", "p2"]
        assert any("+1" in line and "alternate" in line for line in report), report

    @pytest.mark.asyncio
    async def test_missing_seed_column_for_alternate_is_loud_not_silent(self, monkeypatch) -> None:
        import importlib

        ed = importlib.import_module("src.orchestrator.nodes.extract_data")

        async def fake_resolve(origin_config, path, ids):
            return ["p1"]

        monkeypatch.setattr(ed, "_resolve_link_path", fake_resolve)
        report: list[str] = []
        direct = [
            {
                "from_table": "companies",
                "from_column": "id",
                "to_table": "people",
                "to_column": "company_id",
            }
        ]
        alt = [
            {
                "from_table": "companies",
                "from_column": "tax_id",
                "to_table": "people",
                "to_column": "tax_id",
            }
        ]
        keys = await ed._union_link_paths({}, direct, [alt], {"id": ["c1"]}, "crm:people", report)
        assert keys == ["p1"]
        assert any("tax_id" in line and "skipped" in line for line in report), (
            "an alternate route that cannot run must be NAMED in the report"
        )


class TestAllNameMatchesLaw:
    def test_subject_match_filter_is_ilike_not_equality(self) -> None:
        # O-3: named mode takes ALL name matches at once (ER decides which
        # rows are one company) — an equality filter would pre-decide.
        from src.orchestrator.nodes.extract_data import _scope_filter_for

        entry = {"mode": "match", "columns": ["name"]}
        filt, skip = _scope_filter_for(entry, "DISH", [])
        assert not skip
        assert filt["name"]["op"] == "ilike"


class TestCrossOriginLaw:
    @pytest.mark.asyncio
    async def test_unreachable_origin_data_flagged_loudly(self) -> None:
        from src.mcp_server.tools.plan_scope import plan_scope_impl

        schema = _two_route_schema()
        schema["legacy"] = {
            "origin_type": "sqlite",
            "tables": [
                {
                    "name": "payments",
                    "full_name": "payments",
                    "columns": [{"name": "id"}, {"name": "amount"}],
                    "primary_key": ["id"],
                    "foreign_keys": [],
                }
            ],
        }
        out = await plan_scope_impl(
            subject="DISH",
            subject_entity="company",
            target_entities=["company", "payment"],
            schemas=schema,
            llm_config=None,
            origins=None,
        )
        flags = out["scope_plan"].get("cross_origin_unreached")
        assert flags, (
            "related data that exists in an origin the closure cannot traverse "
            "must be a loud gate flag, never a silent omission (G-c)"
        )
        assert "payment" in flags
        assert "legacy" in flags["payment"]
