"""F1b — the mapper's LLM phase must survive the chronic big-schema timeout.

Measured (D4, `.handoff/FIX_ROUND.md` 2026-12-03): every gleif run sent ALL
undecided fields (29) as ONE prompt to a vLLM with a 60 s timeout, timed
out twice, and `Phase 3 complete: llm_decided=0` — the whole mapping phase
lost, the projection left with nothing to thread, value-evidence with no
anchors. Partial success must beat total loss: batch the calls, keep the
decisions that came back, stop burning wall time after two failed calls,
and say LOUDLY how many fields fell to heuristics and why.
"""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import patch

import pytest

import src.llm as llm_pkg
from src.mcp_server.tools.map_fields import _decide_fields_with_llm

_TEMPLATES = {
    "field_mapping": {
        "system": "map the fields",
        "human": (
            "entity={entity_type} table={dest_table}\n"
            "dest:\n{destination_schema}\nfields:\n{source_fields_block}"
        ),
    }
}


class _ScriptedClient:
    """Fake LLMClient: fails when the prompt carries a poison marker (or
    always), otherwise answers exactly the known fields shown in the
    prompt — which is the whole point of batching: small prompt, small
    answer."""

    def __init__(
        self,
        known_fields: list[str],
        *,
        poison_in: str | None = None,
        always_fail: bool = False,
    ):
        self.known_fields = known_fields
        self.prompts: list[str] = []
        self.poison_in = poison_in
        self.always_fail = always_fail

    async def call_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self.prompts.append(user_prompt)
        if self.always_fail or (self.poison_in and self.poison_in in user_prompt):
            raise RuntimeError("Request timed out.")
        return {
            field: {"dest_column": f"dst_of_{field}", "confidence": "high"}
            for field in self.known_fields
            if field in user_prompt
        }


def _fields(n: int, prefix: str = "f") -> list[str]:
    return [f"{prefix}{i:02d}" for i in range(n)]


def _schema(fields: list[str]) -> dict[str, Any]:
    return {f: {"type": "str", "sample_values": [f"{f}-sa", f"{f}-sb"]} for f in fields}


_CANDIDATES = {("company", "dst"): {"name": "dst", "type": "TEXT"}}
_LLM_CONFIG = {"provider": "openai", "model": "m", "api_key": "k"}


def _patched(client: _ScriptedClient):
    return (
        patch.object(llm_pkg, "PROMPT_TEMPLATES", _TEMPLATES),
        patch.object(llm_pkg, "LLMClient", lambda cfg: client),
    )


@pytest.mark.asyncio
async def test_all_undecided_fields_go_in_several_batches_not_one_prompt() -> None:
    """One prompt per sqrt-sized batch (batch size derived from the field
    count, no new constant); every field answered, none dropped."""
    fields = _fields(20)
    client = _ScriptedClient(fields)
    p1, p2 = _patched(client)
    with p1, p2:
        decisions = await _decide_fields_with_llm(
            entity_type="company",
            fields=fields,
            unified_schema=_schema(fields),
            dest_candidates=_CANDIDATES,
            primary_table="company",
            llm_config=dict(_LLM_CONFIG),
        )
    assert decisions is not None
    assert len(decisions) == 20
    assert len(client.prompts) > 1, "the one-prompt-for-everything call is the defect"
    assert len(client.prompts) == 5  # isqrt(20) = 4 fields per call


@pytest.mark.asyncio
async def test_tiny_lists_stay_a_single_call() -> None:
    fields = _fields(2)
    client = _ScriptedClient(fields)
    p1, p2 = _patched(client)
    with p1, p2:
        decisions = await _decide_fields_with_llm(
            entity_type="company",
            fields=fields,
            unified_schema=_schema(fields),
            dest_candidates=_CANDIDATES,
            primary_table="company",
            llm_config=dict(_LLM_CONFIG),
        )
    assert decisions is not None
    assert len(decisions) == 2
    assert len(client.prompts) == 1, "batching must not double the calls on small runs"


@pytest.mark.asyncio
async def test_batch_size_comes_from_llm_config_when_set() -> None:
    fields = _fields(20)
    client = _ScriptedClient(fields)
    p1, p2 = _patched(client)
    with p1, p2:
        decisions = await _decide_fields_with_llm(
            entity_type="company",
            fields=fields,
            unified_schema=_schema(fields),
            dest_candidates=_CANDIDATES,
            primary_table="company",
            llm_config={**_LLM_CONFIG, "field_mapping_batch_size": 7},
        )
    assert decisions is not None
    assert len(decisions) == 20
    assert len(client.prompts) == 3  # ceil(20/7)


@pytest.mark.asyncio
async def test_one_poisoned_batch_loses_only_its_own_fields(caplog) -> None:
    """A chunk that times out costs only the fields inside it — the other
    batches' decisions survive, and the loss is logged."""
    poison_chunk = ["poisonx_a", "poisonx_b", "poisonx_c", "poisonx_d"]
    fields = poison_chunk + _fields(16)
    client = _ScriptedClient(fields, poison_in="poisonx_")
    p1, p2 = _patched(client)
    with caplog.at_level(logging.WARNING):
        with p1, p2:
            decisions = await _decide_fields_with_llm(
                entity_type="company",
                fields=fields,
                unified_schema=_schema(fields),
                dest_candidates=_CANDIDATES,
                primary_table="company",
                llm_config=dict(_LLM_CONFIG),
            )
    assert decisions is not None
    assert len(decisions) == 16
    assert not any(f in decisions for f in poison_chunk)
    assert len(client.prompts) == 5, "the failed batch is asked once, not retried forever"


@pytest.mark.asyncio
async def test_dead_llm_stops_after_two_failed_calls_and_says_so(caplog) -> None:
    """Wall-clock discipline: a vLLM that answers nothing must not make the
    phase ask sqrt(n) timeouts — after two failed calls the phase stops,
    loudly, and every field falls to the heuristic tiers (None)."""
    fields = _fields(20)
    client = _ScriptedClient(fields, always_fail=True)
    p1, p2 = _patched(client)
    with caplog.at_level(logging.WARNING):
        with p1, p2:
            decisions = await _decide_fields_with_llm(
                entity_type="company",
                fields=fields,
                unified_schema=_schema(fields),
                dest_candidates=_CANDIDATES,
                primary_table="company",
                llm_config=dict(_LLM_CONFIG),
            )
    assert decisions is None
    assert len(client.prompts) == 2, "two failed calls is the wall-time budget"
    loud = [r for r in caplog.records if "heuristic" in r.getMessage().lower()]
    assert loud, "the fallback to heuristics must be surfaced in the log"
