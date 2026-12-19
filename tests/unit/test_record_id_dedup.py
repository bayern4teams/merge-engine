"""F5: one record-identity implementation (2026-12-20 audit, finding 8).

resolve_cache used to carry its own _record_id that emitted empty strings
where resolve_entities falls back to the origin_id/table/id keys, so a
record without the _origin_* keys hashed to `::` in the cache and to
`o1:t:5` in the matcher — two different record sets could then share one
cache key. The copies must never disagree again.
"""

from src.mcp_server.tools import resolve_cache, resolve_entities


def test_record_id_fallbacks_agree() -> None:
    rec = {"origin_id": "o1", "table": "t", "id": 5}  # no _origin_* keys
    assert resolve_cache._record_id(rec) == resolve_entities._record_id(rec)


def test_record_id_canonical_keys_agree() -> None:
    rec = {"_origin_id": "o1", "_origin_table": "t", "_origin_id_row": 7}
    assert resolve_cache._record_id(rec) == resolve_entities._record_id(rec) == "o1:t:7"
