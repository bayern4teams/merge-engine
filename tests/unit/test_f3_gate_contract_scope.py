"""F3 (I-11) — the P10 coverage invariant must not judge entities the
destination CONTRACT never includes.

Measured (D3, `.handoff/I11.coverage-diag.md`): on pagila/diffbot/zoominfo/
linkedin/chinook the coverage-0 violators are EXACTLY the source tables
absent from the destination DDL (film_actor, payment, contact, experience,
location...). The mapper SAW every column and honestly skipped it ("no
destination column in the provided schema" — the CORRECT refusal, the
contract forbids inventing columns), yet `pre_load_gate` judged every
extracted entity's mapped/width against a median-derived floor, so a
guaranteed 0 refused the whole load and the suite scored missing-100%.

Fix shape (gate-scope, NOT a relaxation): an entity whose destination table
resolution lands OUTSIDE the run's actual destination tables is never
written by the loader (the P17 defect path holds it) — so its mapping
coverage is a meaningless measure. It is exempted from the coverage
judgment AND from the median, and NAMED in the payload (`coverage_exempt`)
— loud, never silent. Contract entities are judged exactly as before;
excluding the guaranteed zeros actually RAISES the median floor, and if
nothing would remain judged the exemption is dropped and the old (failing)
behavior stands.
"""

from __future__ import annotations

from src.orchestrator.nodes.load_data import pre_load_gate


def _entity(name: str, mapped: int, unmapped: int) -> dict:
    return {
        "mappings": {f"c{i}": {"dest_column": f"c{i}", "dest_table": name} for i in range(mapped)},
        "unmapped": [{"field": f"u{i}"} for i in range(unmapped)],
    }


def _state(entities: dict[str, tuple[int, int]], destination: dict | None = None) -> dict:
    field_mappings, unmapped = {}, {}
    for e, (m, u) in entities.items():
        spec = _entity(e, m, u)
        field_mappings[e] = spec["mappings"]
        unmapped[e] = spec["unmapped"]
    state: dict = {
        "extracted_data": {},
        "entity_clusters": {},
        "unified_entities": {e: [] for e in entities},
        "field_mappings": field_mappings,
        "unmapped_fields": unmapped,
    }
    if destination is not None:
        state["destination"] = destination
    return state


_CONTRACT = ["company", "person", "film", "actor"]
_DEST = {"tables": {"company": "company", "person": "person"}}


def test_out_of_contract_junction_is_exempt_and_named() -> None:
    """The measured pagila/diffbot shape: contract entities at healthy
    coverage + one junction whose destination table does not exist. The
    gate must PASS and must NAME the exempted entity."""
    state = _state(
        {"company": (8, 2), "person": (6, 2), "film_actor": (0, 3)},
        destination=_DEST,
    )
    gate = pre_load_gate(state, contract_tables=_CONTRACT)
    assert not gate["would_fail"], gate["entities_violating"]
    assert "film_actor" not in gate["entities_violating"]["mapping_coverage"]
    assert "film_actor" in gate["coverage_exempt"]
    assert "contract" in gate["coverage_exempt"]["film_actor"].lower()


def test_in_contract_low_coverage_still_violates() -> None:
    """The gate is NOT relaxed: an entity that IS in the contract and maps
    badly still refuses the load."""
    state = _state(
        {"company": (8, 2), "person": (6, 2), "contact": (0, 8)},
        destination=_DEST,
    )
    gate = pre_load_gate(state, contract_tables=["company", "person", "contact"])
    assert gate["would_fail"]
    assert "contact" in gate["entities_violating"]["mapping_coverage"]
    assert not gate["coverage_exempt"]


def test_exempt_zeros_leave_the_median_so_the_floor_gets_STRICTER() -> None:
    """The exemption is not a cover for weakening the floor: the guaranteed
    zeros no longer drag the median DOWN. Contract coverages
    .9/.9/.25/.25 + one out-of-contract 0: median over judged entities is
    .575 -> floor .2875 -> the .25 entities violate — while the junction is
    named exempt instead."""
    state = _state(
        {
            "a": (9, 1),
            "b": (9, 1),
            "c": (1, 3),
            "d": (1, 3),
            "junction_x": (0, 4),
        },
        destination={
            "tables": {"a": "a", "b": "b", "c": "c", "d": "d"},
        },
    )
    gate = pre_load_gate(state, contract_tables=["a", "b", "c", "d"])
    violating = gate["entities_violating"]["mapping_coverage"]
    assert {"c", "d"} <= set(violating)
    assert "junction_x" not in violating
    assert "junction_x" in gate["coverage_exempt"]


def test_no_contract_information_behaves_exactly_as_before() -> None:
    """Without a contract source (no connector tables, empty destination
    config) nothing is exempted — the gate keeps its old judgment, however
    harsh: honesty over silence."""
    state = _state({"company": (8, 2), "film_actor": (0, 3)})
    gate = pre_load_gate(state)
    assert gate["would_fail"]
    assert "film_actor" in gate["entities_violating"]["mapping_coverage"]
    assert gate["coverage_exempt"] == {}


def test_exempting_everything_would_leave_nothing_judged_so_it_is_dropped() -> None:
    """A run whose every entity is out of contract maps nothing to anything
    — the exemption would leave the invariant vacuous. It is dropped and
    the old failing judgment stands: a run that can write nothing still
    refuses loudly."""
    state = _state({"film_actor": (0, 3), "payment": (0, 7)}, destination=_DEST)
    gate = pre_load_gate(state, contract_tables=_CONTRACT)
    assert gate["would_fail"]
    assert gate["coverage_exempt"] == {}


def test_in_contract_destination_still_judged_via_destination_config() -> None:
    """Contract resolution uses the engine's own loader resolution
    (`_resolve_dest_table`): an entity configured onto an existing
    destination table is judged, however it is named."""
    state = _state(
        {"company": (8, 2), "firm": (0, 5)},
        destination={"tables": {"company": "company", "firm": "company"}},
    )
    gate = pre_load_gate(state, contract_tables=_CONTRACT)
    assert "firm" not in gate["coverage_exempt"], "firm resolves onto the contract's company table"
    assert gate["would_fail"], "an in-contract entity at coverage 0 must still refuse the load"
