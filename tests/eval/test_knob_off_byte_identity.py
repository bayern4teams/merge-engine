"""Embeddings-wave law: every S2/S3/S4 feature is knob-off byte-identical.

Owner ratifies any default flip; until then the pipeline must behave exactly
as it did BEFORE the embeddings wave — to the byte. The baseline hash below
was measured on `feat/part1-fixes` tip d03eae1 (pre-wave code) over a fixed
synthetic corpus, LLM off, caches off, and reproduced twice for stability
(2026-12-21). It is the whole claim of this file; see
.handoff/FIX_ROUND.md ROUND 3 for provenance.

If this test fails, a knob-off path changed default behaviour: that is the
S1-S4 violation class, not a flake.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from src.mcp_server.tools.resolve_entities import resolve_entities_impl

PRE_WAVE_OUTPUT_SHA256 = "e635f8004e0ec3d2162175b91fce6c5392ab88b3ed9228dd4d6a1c9e584f5d2c"

# Fixed corpus: brand-twins, division, aggregator-ish site, blank-website
# twins, brand-vs-fund shape — the regression families of rounds 1-2.
RECORDS: list[dict[str, Any]] = [
    {
        "_origin_id": "a",
        "_origin_table": "co",
        "_origin_id_row": "1",
        "name": "Boeing Co",
        "website": "https://www.boeing.com/x",
    },
    {
        "_origin_id": "a",
        "_origin_table": "co",
        "_origin_id_row": "2",
        "name": "BOEING COMPANY",
        "website": "boeing.com",
    },
    {
        "_origin_id": "b",
        "_origin_table": "co2",
        "_origin_id_row": "1",
        "name": "Boeing Mesa Fire Dept",
        "website": "boeing.com/fire",
    },
    {
        "_origin_id": "b",
        "_origin_table": "co2",
        "_origin_id_row": "2",
        "name": "Airbus SE",
        "website": "airbus.com",
    },
    {
        "_origin_id": "b",
        "_origin_table": "co2",
        "_origin_id_row": "3",
        "name": "Airbus Societe",
        "website": "https://airbus.com.fr/",
    },
    {
        "_origin_id": "c",
        "_origin_table": "co3",
        "_origin_id_row": "1",
        "name": "Dish Network LLC",
        "website": "dishnetwork.com",
    },
    {
        "_origin_id": "c",
        "_origin_table": "co3",
        "_origin_id_row": "2",
        "name": "DISH Network",
        "website": "dish.com",
    },
    {
        "_origin_id": "c",
        "_origin_table": "co3",
        "_origin_id_row": "3",
        "name": "DirecTV Dealer 29",
        "website": "directvdealer.com",
    },
    {
        "_origin_id": "c",
        "_origin_table": "co3",
        "_origin_id_row": "4",
        "name": "Nestle SA",
        "website": "",
    },
    {
        "_origin_id": "c",
        "_origin_table": "co3",
        "_origin_id_row": "5",
        "name": "Nestle S.A.",
        "website": "",
    },
    {
        "_origin_id": "d",
        "_origin_table": "co4",
        "_origin_id_row": "1",
        "name": "Techstars Ventures",
        "website": "",
    },
    {
        "_origin_id": "d",
        "_origin_table": "co4",
        "_origin_id_row": "2",
        "name": "Techstars",
        "website": "techstars.com",
    },
]


def _canonical_output() -> str:
    result = asyncio.run(
        resolve_entities_impl(
            entity_type="company",
            records=[dict(r) for r in RECORDS],
            llm_config=None,
            matching_config=None,
        )
    )
    return json.dumps(result, sort_keys=True, default=str)


def test_default_knob_output_matches_pre_wave_hash() -> None:
    blob = _canonical_output()
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    assert digest == PRE_WAVE_OUTPUT_SHA256, (
        "default-knob resolve output moved away from the pre-wave baseline — "
        "an S1-S4 feature leaked past its OFF state (or the corpus/hash in "
        "this file was edited; the baseline may only move with an owner-"
        "ratified default flip)."
    )


def test_enabled_knob_without_endpoint_is_byte_identical_to_off() -> None:
    """Law: a model outage is a LOUD skip, never a different result.

    ANN enabled + no endpoint section configured: the tier must fail into a
    skip and the run's output must equal the knob-off output byte for byte.
    """
    enabled = {
        "ann_blocking_enabled": True,
        "ann_blocking_min_records": 2,
        "ann_blocking_max_records": 50_000,
        "ann_blocking_top_k": 4,
        "ann_blocking_similarity": 0.8,
        "ann_blocking_row_chunk": 64,
        # deliberately NO embedding_config: the endpoint is "down/absent"
    }
    result_enabled = asyncio.run(
        resolve_entities_impl(
            entity_type="company",
            records=[dict(r) for r in RECORDS],
            llm_config=None,
            matching_config=dict(enabled),
        )
    )
    off_blob = _canonical_output()
    enabled_blob = json.dumps(result_enabled, sort_keys=True, default=str)
    assert (
        hashlib.sha256(enabled_blob.encode("utf-8")).hexdigest()
        == hashlib.sha256(off_blob.encode("utf-8")).hexdigest()
    )
