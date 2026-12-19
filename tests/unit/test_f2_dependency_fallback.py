"""F2 / I-15: a cycle in the UNVERIFIED fallback tree must not kill the run.

Measured 3/3 on the linkedin compositions (`.handoff/I15.join-graph-linkedin.md`,
BENCH agent — deterministic replay of the dead runs' own checkpoint inputs):
zero declared FKs exist in the origins; every fallback-tree edge is the
"Column match heuristic"; the cyclic core is ONE collapsed 2-edge pair
(linkedin `company.industry_id -> industry`, truth-labeled
`polymorphic_not_fk`, 99.6 % dangling values, against the real
`companyindustry.companyid -> company`). On a deps-LLM timeout the node's
except-handler called `topological_sort(fallback_tree)` INSIDE the handler;
the `ValueError: Circular dependency detected` escaped it and killed the
whole workflow BEFORE the human dependency gate — the "Review carefully
before approving" warning never got a reviewer.

Two engine fixes, this file pins both:
1. `_matrix_to_dependency_tree(..., graph=...)`: the sampled join graph has
   already evaluated the table pair against real values; when it did and
   this direction never made a verified edge, the name guess is REFUTED and
   must not enter the fallback tree. A graph that never touched the pair
   stays silent — its absence is NOT refutation (the heuristic stays).
2. `_break_fallback_cycles`: if the fallback tree still cycles, cut the
   weakest edge (never a declared FK while a heuristic remains; ties
   deterministic), report every cut in the warning, and hand the run to the
   deps gate — degrade, not abort.
"""

from __future__ import annotations

import pytest

from src.mcp_server.tools.join_graph import JoinEdge, JoinGraph
from src.orchestrator.nodes.analyze_dependencies import (
    _break_fallback_cycles,
    _matrix_to_dependency_tree,
)
from src.orchestrator.utils.dependency_sort import topological_sort


def _matrix() -> list[dict[str, str]]:
    """The measured cycle: entity-collapse of linkedin's (bogus) direction
    and diffbot's (real) direction into one entity pair."""
    return [
        {
            "child_origin": "linkedin",
            "child_table": "company",
            "child_column": "industry_id",
            "parent_origin": "linkedin",
            "parent_table": "industry",
            "parent_column": "id",
            "child_entity": "company",
            "parent_entity": "company_industry",
            "rationale": "Column match heuristic: company.industry_id references industry",
        },
        {
            "child_origin": "diffbot",
            "child_table": "companyindustry",
            "child_column": "companyid",
            "parent_origin": "diffbot",
            "parent_table": "company",
            "parent_column": "companyid",
            "child_entity": "company_industry",
            "parent_entity": "company",
            "rationale": "Column match heuristic: companyindustry.companyid references company",
        },
    ]


def _graph(*, with_real_edge: bool, with_pair_edges: bool) -> JoinGraph:
    g = JoinGraph()
    for node in (
        ("linkedin", "company"),
        ("linkedin", "industry"),
        ("diffbot", "company"),
        ("diffbot", "companyindustry"),
    ):
        g.add_node(node)
    if with_real_edge:
        g.add_edge(
            JoinEdge(
                child_origin="diffbot",
                child_table="companyindustry",
                child_column="companyid",
                parent_origin="diffbot",
                parent_table="company",
                parent_column="companyid",
                confidence="verified",
                overlap_ratio=1.0,
                rationale="inclusion verified on sampled values",
            )
        )
    if with_pair_edges:
        # the graph evaluated the linkedin pair and did NOT confirm it (no
        # verified edge in either direction) — evaluation without agreement
        # is the refutation signal.
        g.add_edge(
            JoinEdge(
                child_origin="linkedin",
                child_table="company",
                child_column="industry_id",
                parent_origin="linkedin",
                parent_table="industry",
                parent_column="id",
                confidence="heuristic",
                overlap_ratio=0.004,
                rationale="name pattern; sampled containment failed",
            )
        )
    return g


class TestGraphRefutation:
    def test_evaluated_unconfirmed_pair_is_refuted(self) -> None:
        g = _graph(with_real_edge=True, with_pair_edges=True)
        tree = _matrix_to_dependency_tree(_matrix(), ["company", "company_industry"], graph=g)
        assert tree["company"] == [], "linkedin's dangling name-guess must not enter the tree"
        assert tree["company_industry"] == ["company"]
        topological_sort(tree)  # must not raise

    def test_silent_graph_is_not_refutation(self) -> None:
        """A graph that never touched the linkedin pair says nothing — the
        heuristic entry stays (today's behavior); the cycle breaker below is
        what saves the run."""
        g = _graph(with_real_edge=True, with_pair_edges=False)
        tree = _matrix_to_dependency_tree(_matrix(), ["company", "company_industry"], graph=g)
        assert tree["company"] == ["company_industry"]

    def test_verified_direction_is_kept(self) -> None:
        g = _graph(with_real_edge=True, with_pair_edges=True)
        tree = _matrix_to_dependency_tree(_matrix(), ["company", "company_industry"], graph=g)
        assert tree["company_industry"] == ["company"], "the real FK must never be refuted"

    def test_no_graph_byte_identical(self) -> None:
        m = _matrix()
        assert _matrix_to_dependency_tree(m, ["company", "company_industry"]) == (
            _matrix_to_dependency_tree(m, ["company", "company_industry"], graph=None)
        )


class TestBreakFallbackCycles:
    def test_no_cycle_untouched(self) -> None:
        tree = {"company": [], "person": ["company"]}
        out, removed = _break_fallback_cycles(tree, [])
        assert out == tree
        assert removed == []

    def test_heuristic_pair_cycle_broken_with_report(self) -> None:
        tree = {"company": ["company_industry"], "company_industry": ["company"]}
        out, removed = _break_fallback_cycles(tree, _matrix())
        assert not _cyclic(out)
        order = topological_sort(out)  # must not raise
        assert {"company", "company_industry"} == set(order)
        assert len(removed) == 1
        assert "company" in removed[0]

    def test_declared_edge_never_cut_while_a_heuristic_remains(self) -> None:
        matrix = [
            {
                "child_entity": "invoice",
                "parent_entity": "customer",
                "rationale": "Declared FK: invoice.customer_id -> customer.id",
            },
            {
                "child_entity": "customer",
                "parent_entity": "invoice",
                "rationale": "Column match heuristic: customer.invoice_id references invoice",
            },
        ]
        tree = {"invoice": ["customer"], "customer": ["invoice"]}
        out, removed = _break_fallback_cycles(tree, matrix)
        assert out["invoice"] == ["customer"], "the declared FK must survive"
        assert out["customer"] == []
        assert len(removed) == 1

    def test_all_declared_cycle_still_broken_but_reported(self) -> None:
        matrix = [
            {"child_entity": "a", "parent_entity": "b", "rationale": "Declared FK: x"},
            {"child_entity": "b", "parent_entity": "a", "rationale": "Declared FK: y"},
        ]
        tree = {"a": ["b"], "b": ["a"]}
        out, removed = _break_fallback_cycles(tree, matrix)
        assert not _cyclic(out)
        assert len(removed) == 1


class TestNodeDegradesToGate:
    """End-to-end shape of the I-15 crash: LLM timeout + cyclic fallback =>
    the node must RETURN (warning + order + errors) for the deps gate, not
    die inside its own except-handler."""

    @pytest.mark.asyncio
    async def test_llm_timeout_with_cyclic_matrix_returns_fallback(self) -> None:
        from unittest.mock import AsyncMock, MagicMock, patch

        from src.orchestrator.nodes.analyze_dependencies import analyze_dependencies

        state = {
            "user_request": "Merge everything",
            "run_id": "t",
            "target_entities": ["company", "industry", "other_entity"],
            "origins": {},
            "schemas": {
                "o1": {
                    "tables": [
                        {
                            "name": "company",
                            "columns": [
                                {"name": "id", "type": "TEXT"},
                                {"name": "industry_id", "type": "TEXT"},
                            ],
                        },
                        {
                            "name": "industry",
                            "columns": [
                                {"name": "id", "type": "TEXT"},
                                {"name": "company_id", "type": "TEXT"},
                            ],
                        },
                        {
                            "name": "other",
                            "columns": [{"name": "id", "type": "TEXT"}],
                        },
                    ]
                }
            },
            "entity_tables": {
                "company": [{"origin_id": "o1", "table": "company"}],
                "industry": [{"origin_id": "o1", "table": "industry"}],
                "other_entity": [{"origin_id": "o1", "table": "other"}],
            },
            "llm_config": {"provider": "openai", "model": "m", "api_key": "k"},
            "errors": [],
        }
        mock_client = MagicMock()
        mock_client.call_json = AsyncMock(side_effect=Exception("Request timed out."))
        with (
            patch(
                "src.orchestrator.nodes.analyze_dependencies.LLMClient",
                return_value=mock_client,
            ),
            patch("src.orchestrator.nodes.analyze_dependencies.PROMPT_TEMPLATES", {}),
            patch(
                "src.orchestrator.nodes.analyze_dependencies.build_join_graph",
                new=AsyncMock(return_value=_partial_graph()),
            ),
            patch(
                "src.orchestrator.nodes.analyze_dependencies.classify_junction_and_weak_tables",
                new=AsyncMock(return_value={}),
            ),
            patch(
                "src.orchestrator.nodes.analyze_dependencies.derive_relationship_edges",
                new=AsyncMock(return_value={"edges": [], "cycles": []}),
            ),
        ):
            result = await analyze_dependencies(state)

        assert result["dependency_analysis_origin"] == "FALLBACK"
        assert not _cyclic(result["dependency_tree"])
        assert {"company", "industry"} <= set(result["extraction_order"])
        assert "Circular" in (result["dependency_analysis_warning"] or ""), (
            "the warning payload must name the broken cycle — loud, never silent"
        )


def _partial_graph() -> JoinGraph:
    """Partial coverage forces the LLM path (an entity resting on an
    UNVERIFIED candidate is not "covered"); the edge touches a THIRD table,
    so the company<->industry pair itself stays un-evaluated — the silent
    graph must leave the heuristic cycle to the breaker, not to refutation."""
    g = JoinGraph()
    g.add_edge(
        JoinEdge(
            child_origin="o1",
            child_table="company",
            child_column="manager_id",
            parent_origin="o1",
            parent_table="other",
            parent_column="id",
            confidence="heuristic",
            overlap_ratio=None,
            rationale="unverified candidate",
        )
    )
    return g


def _cyclic(tree: dict[str, list[str]]) -> bool:
    from src.orchestrator.nodes.analyze_dependencies import _has_cycle

    return _has_cycle(tree)


def removed_note(result: dict) -> bool:
    return "cycle" in (result["dependency_analysis_warning"] or "").lower()
