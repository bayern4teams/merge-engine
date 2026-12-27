"""FIX-58 (issue #12): destination-alias identity hijack — acceptance suite.

Root cause (proven in .handoff/fix58_forensic/report.md: 6/6 offline
reproductions against the v8-layout destination contract, run 6a221783):

  1. FIX-28 law-2 (``dest_family.provisioned_tables``) misfires on class-
     table inheritance: a root's PK ``id`` that is ALSO an FK to the
     ``entity`` super-type made the root look "provisioned elsewhere", so
     the true roots (company/person/contract/product) were STRIPPED from
     the destination contract while ``company_alias``/``person_alias``
     stayed.
  2. The FIX-19 contract-wins rename then exact-missed ``company`` (not in
     the mangled contract), and the compound-token fallback in
     ``entity_aliases.concept_matches`` token-matched ``company_alias`` —
     the whole dependency tree re-keyed onto an alias table.
  3. ``explicit_target_entities`` rode the hijacked tree verbatim.

Fixes under test: F1 (law-2 never fires on a PK-FK into a law-1
super-type — constraint-graph rule, no name lists), F2 (identity renames
ONLY via exact / whole-word alias-group match; the token fallback is
structurally absent from the identity path), F3 (loud gate-level RED:
every rename is re-audited independently of the resolver that produced it;
violation ⇒ set failure + escalate).

Everything here runs offline: a fake connector stands in for the
destination, and the request_parsing LLM payload is the recorded shape
from the reproduction.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mcp_server.tools.dest_family import provisioned_tables
from src.orchestrator.nodes.parse_request import _destination_contract_tables, parse_request
from src.orchestrator.utils.entity_aliases import (
    concept_matches,
    resolve_dest_table,
    resolve_dest_table_identity,
)

# ── the v8-layout destination contract (offline fixture connector) ─────────

_V8_TABLES = [
    "company",
    "company_alias",
    "contract",
    "entity",
    "entity_history",
    "fact_observations",
    "person",
    "person_alias",
    "product",
]

# Class-table inheritance: these tables' PK ``id`` is ALSO an FK to the
# shared ``entity`` super-type. The pipeline writes them itself via
# ensure_entity_chain — they are true roots, NOT item-provisioned facts.
_SUPER_CHAIN = {"company": "entity", "person": "entity", "contract": "entity", "product": "entity"}

_PK = {
    "company": "id",
    "company_alias": "id",  # alias PKs are their own — NOT an FK (forensic §2)
    "person": "id",
    "person_alias": "id",
    "contract": "id",
    "product": "id",
    "entity": "id",
    "entity_history": "history_id",
    "fact_observations": "observation_id",
}

_FKS = {
    "company": {"id": "entity"},
    "person": {"id": "entity"},
    "contract": {"id": "entity"},
    "product": {"id": "entity"},
    "company_alias": {"company_id": "company"},
    "person_alias": {"person_id": "person"},
    # an item-provisioned fact: its PK IS a foreign key into a business
    # table — law-2 must keep classifying it as provisioned.
    "fact_observations": {"observation_id": "contract"},
    "entity": {},
    "entity_history": {},
}


class FakeV8Destination:
    """Offline stand-in for the v8-layout PostgreSQL destination."""

    def list_tables(self) -> list[str]:
        return list(_V8_TABLES)

    def get_table_schema(self, table: str) -> dict[str, Any]:
        return {"primary_key": _PK.get(table)}

    def get_foreign_keys(self, table: str) -> dict[str, str]:
        return dict(_FKS.get(table, {}))

    def get_entity_supertype_chain(self, table: str) -> list[str]:
        sup = _SUPER_CHAIN.get(table)
        return [sup] if sup else []


_DESTINATION = {
    "type": "postgresql",
    "host": "db.invalid",
    "port": 5432,
    "database": "crm_er",
    "schema": "public",
}


def _source_state() -> dict[str, Any]:
    return {
        "user_request": "Merge companies and their contacts into our CRM company table",
        "target_entities": [],
        "schemas": {
            "origin_1": {
                "origin_type": "clickhouse",
                "tables": [
                    {"name": "company", "columns": [{"name": "id"}, {"name": "name"}]},
                    {"name": "company_contact", "columns": [{"name": "id"}, {"name": "email"}]},
                ],
            }
        },
        "destination": dict(_DESTINATION),
        "llm_config": {"provider": "openai", "model": "gpt-4o", "api_key": "test_key"},
        "errors": [],
    }


# Recorded request_parsing payload (the reproduction's LLM answer — offline,
# per the forensic report's reproduction scripts).
_RECORDED_LLM = {
    "group_names": {"company": "company"},
    "explicit_groups": ["company"],
    "subject": "company",
    "scope_type": "company",
    "notes": "",
}


def _run_parse_request(state: dict[str, Any], identity_resolver: Any = None) -> dict[str, Any]:
    client = MagicMock()
    client.call_json = AsyncMock(return_value=dict(_RECORDED_LLM))
    prompts = {
        "request_parsing": {
            "system": "Name entity groups. Return only JSON.",
            "human": "Groups: {group_catalog}\nRequest: {user_request}",
        }
    }
    with (
        patch(
            "src.mcp_server.tools.load_data._get_destination_connector",
            return_value=FakeV8Destination(),
        ),
        patch("src.orchestrator.nodes.parse_request.LLMClient", return_value=client),
        patch("src.orchestrator.nodes.parse_request.PROMPT_TEMPLATES", prompts),
    ):
        if identity_resolver is not None:
            with patch(
                "src.orchestrator.nodes.parse_request.resolve_dest_table_identity",
                identity_resolver,
            ):
                return _run(client, state)
        return _run(client, state)


def _run(client: MagicMock, state: dict[str, Any]) -> dict[str, Any]:
    import asyncio

    return asyncio.run(parse_request(dict(state)))


# ── (i) tree roots stay source-canonical ────────────────────────────────────


class TestF1ContractRoots:
    def test_class_inheritance_roots_stay_in_the_contract(self) -> None:
        """F1: PK-FK into a law-1 super-type is class inheritance, not
        provisioning — the true roots must survive the contract filter."""
        with patch(
            "src.mcp_server.tools.load_data._get_destination_connector",
            return_value=FakeV8Destination(),
        ):
            contract = _destination_contract_tables({"destination": dict(_DESTINATION)})
        assert contract is not None
        for root in ("company", "person", "contract", "product"):
            assert root in contract, f"F1 regression: root '{root}' stripped again"
        assert "company_alias" in contract
        assert "person_alias" in contract
        # law-1/law-2 exclusions still work:
        assert "entity" not in contract
        assert "entity_history" not in contract
        assert "fact_observations" in provisioned_tables(FakeV8Destination(), _V8_TABLES), (
            "law-2 must still classify a genuine item-provisioned fact"
        )

    def test_contract_roots_match_the_source_roots(self) -> None:
        """The post-fix contract admits exactly the forensic §4 expectation:
        re-key cannot find ANY alias to land on because the roots are back
        and resolve exactly."""
        with patch(
            "src.mcp_server.tools.load_data._get_destination_connector",
            return_value=FakeV8Destination(),
        ):
            contract = _destination_contract_tables({"destination": dict(_DESTINATION)})
        assert resolve_dest_table_identity("company", contract or []) == "company"
        assert resolve_dest_table_identity("person", contract or []) == "person"


class TestF2IdentityLaw:
    def test_identity_rename_cannot_reach_an_alias_sibling(self) -> None:
        # the pre-fix resolver's exact leak, structurally closed:
        assert resolve_dest_table("company", ["company_alias", "person_alias"]) == "company_alias"
        assert resolve_dest_table_identity("company", ["company_alias", "person_alias"]) is None

    def test_whole_word_alias_group_still_resolves(self) -> None:
        assert resolve_dest_table_identity("paper", ["publication", "company"]) == "publication"
        assert resolve_dest_table_identity("papers", ["publication", "company"]) == "publication"

    def test_recall_path_is_untouched(self) -> None:
        # FINDING still uses the token fallback (that is its job):
        assert concept_matches("contact", "contact_email")
        assert resolve_dest_table("contact", ["contact_email"]) == "contact_email"

    def test_no_identity_call_site_uses_the_token_fallback(self) -> None:
        import inspect

        import src.orchestrator.nodes.parse_request as pr

        src_text = inspect.getsource(pr)
        assert "resolve_dest_table_seq" not in src_text, (
            "F2: the identity path must not import/call the seq (fallback) resolver"
        )


class TestEndToEnd:
    def test_deps_inputs_are_source_canonical(self) -> None:
        """(i)+(ii): with the v8 contract present, the tree keys and the
        explicit list are SOURCE names — never company_alias."""
        result = _run_parse_request(_source_state())
        assert "failure" not in result, result.get("errors")
        # company_contact deterministically groups as its own `contact`
        # entity; the law under test is that NOTHING lands on the alias
        # tables regardless of how many groups the source yields.
        assert sorted(result["target_entities"]) == ["company", "contact"]
        assert result["explicit_target_entities"] == ["company"]
        assert set(result["entity_tables"]) == {"company", "contact"}
        for key in result["entity_tables"]:
            assert "alias" not in key

    def test_tree_is_byte_identical_across_three_replays(self) -> None:
        """(iii): the outcome is deterministic code over structure — hash it."""

        def digest() -> str:
            r = _run_parse_request(_source_state())
            payload = {
                "target_entities": r["target_entities"],
                "explicit_target_entities": r["explicit_target_entities"],
                "entity_tables": r["entity_tables"],
            }
            return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

        a, b, c = digest(), digest(), digest()
        assert a == b == c

    def test_f3_fires_loud_red_on_pre_fix_state(self) -> None:
        """(iv): simulate the full PRE-FIX world — pre-F1 contract filter
        (roots stripped by the unguarded law-2) AND the pre-F2 fuzzy
        resolver — the F3 gate, which re-audits every applied rename through
        the raw alias primitives INSTEAD of trusting the resolver, must
        escalate instead of silently presenting alias roots."""

        def pre_fix_resolver(concept: str, tables: list[str]) -> str | None:
            return next((t for t in tables if concept_matches(concept, t)), None)

        def pre_fix_provisioned(connector: Any, tables: list[str]) -> set[str]:
            # FIX-28 as shipped pre-F1: law-1 chain + law-2 "PK is an FK"
            # with NO class-inheritance guard.
            table_set = set(tables)
            out: set[str] = set()
            get_chain = getattr(connector, "get_entity_supertype_chain", None)
            if callable(get_chain):
                for table in table_set:
                    for anc in get_chain(table) or ():
                        if anc in table_set and anc != table:
                            out.add(anc)
            for table in table_set:
                pk = connector.get_table_schema(table).get("primary_key")
                if pk and connector.get_foreign_keys(table).get(pk):
                    out.add(table)
            return out

        with patch(
            "src.mcp_server.tools.dest_family.provisioned_tables",
            pre_fix_provisioned,
        ):
            result = _run_parse_request(_source_state(), identity_resolver=pre_fix_resolver)
        assert "failure" in result, "F3 gate must fire on pre-fix resolver state"
        assert result["failure"]["disposition"] == "escalate"
        assert "identity gate RED" in result["failure"]["error"]
        assert "company->company_alias" in result["failure"]["error"]
        assert result.get("errors"), "gate must be loud in errors too"

    def test_no_contract_means_no_gate_noise(self) -> None:
        """Destination unreachable/unset ⇒ pre-existing behavior preserved
        (names stay deterministic-resolved; no phantom gate failure)."""
        state = _source_state()
        state.pop("destination")
        result = _run_parse_request(state)
        assert "failure" not in result
        assert sorted(result["target_entities"]) == ["company", "contact"]


if __name__ == "__main__":  # local replay convenience
    raise SystemExit(pytest.main([__file__, "-q", "-p", "no:randomly"]))
