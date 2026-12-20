"""Round-2 P2-1: the shipped block-cap default must not destroy recall.

Law (punch list P2-1):
  (a) the shipped default is OFF (0) — an opt-in knob, never a silent recall
      tax;
  (b) when enabled, the trim is SIMILARITY-FIRST: a member of an exact or
      near-exact (same normalized name + same registrable site) pair inside
      the block is never evicted — the cap eats singletons first;
  (c) what the cap discards is COUNTED honestly: pairs_pruned_by_block_cap_ub
      and, when non-zero, the same truth in ``uncompared_pairs`` (the P20
      honesty law: truth or gone — no silent 0 while members are dropped).

Evidence: replay Pass A (shipped cap 20) kept 3/219 = 1.4% of byte-identical
duplicate pairs; cap-off kept 219/219 (report clause (f)).
"""

from src.mcp_server.tools.resolve_entities import _generate_candidate_pairs
from src.utils.config_loader import MatchingConfig


def _rec(i, **fields):
    return {
        **fields,
        "_origin_id": "origin_u",
        "_origin_table": "u.company",
        "_origin_id_row": f"#{i}",
    }


def _rid(r):
    return f"{r['_origin_id']}:{r['_origin_table']}:{r['_origin_id_row']}"


def _giant_block(n_dup_groups=6, n_singletons=40):
    """One oversized block: dup groups share name+site (byte-identical
    payloads); singletons share only the block's generic token."""
    recs = []
    i = 0
    for g in range(n_dup_groups):
        for _ in range(2):
            recs.append(
                _rec(
                    i,
                    entityname=f"Twinworks {g}",
                    website="https://network-hub.example",
                    alldescriptions="network hub directory listing",
                )
            )
            i += 1
    for s in range(n_singletons):
        recs.append(
            _rec(
                i,
                entityname=f"Lonely Entry {s}",
                website="https://network-hub.example",
                alldescriptions="network hub directory listing",
            )
        )
        i += 1
    return recs


def test_shipped_default_is_off():
    """P2-1(a): the Pydantic default is owner-approved OFF (round-2 punch
    list); any cap is an explicit operator opt-in."""
    assert MatchingConfig().block_max_size == 0


def test_trim_never_evicts_exact_duplicate_members():
    """P2-1(b): with the cap ON and far below the block size, every member of
    a planted exact-duplicate pair must still be compared with its twin."""
    recs = _giant_block()
    twin_pairs = []
    for g in range(6):
        a, b = recs[2 * g], recs[2 * g + 1]
        twin_pairs.append(frozenset((_rid(a), _rid(b))))
    stats: dict = {}
    pairs = _generate_candidate_pairs(recs, None, stats=stats, block_max_size=5)
    got = {frozenset((p[0], p[1])) for p in pairs}
    lost = [t for t in twin_pairs if t not in got]
    assert not lost, f"cap=5 evicted {len(lost)} exact-duplicate pairings"


def test_trim_near_exact_variants_are_kept_too():
    """Near-exact (presentation-only) name variants on the same registrable
    site — www vs bare host, trailing punctuation — are the same pair law."""
    recs = [
        _rec(
            0,
            entityname="Twinworks Ltd",
            website="https://www.network-hub.example",
            alldescriptions="network hub directory listing",
        ),
        _rec(
            1,
            entityname="Twinworks Ltd.",
            website="network-hub.example",
            alldescriptions="network hub directory listing",
        ),
    ] + [
        _rec(
            10 + s,
            entityname=f"Lonely Entry {s}",
            website="https://network-hub.example",
            alldescriptions="network hub directory listing",
        )
        for s in range(30)
    ]
    stats: dict = {}
    pairs = _generate_candidate_pairs(recs, None, stats=stats, block_max_size=3)
    got = {frozenset((p[0], p[1])) for p in pairs}
    assert frozenset((_rid(recs[0]), _rid(recs[1]))) in got


def test_trim_discard_count_is_honest():
    """P2-1(c): the count of pairs lost to the cap is reported — in
    pairs_pruned_by_block_cap_ub and in uncompared_pairs — never a silent 0."""
    recs = _giant_block(n_dup_groups=2, n_singletons=50)
    stats: dict = {}
    pairs = _generate_candidate_pairs(recs, None, stats=stats, block_max_size=4)
    assert stats.get("block_members_trimmed", 0) > 0
    lost_ub = stats.get("pairs_pruned_by_block_cap_ub")
    assert lost_ub, "cap discarded members but reported no pair loss"
    assert lost_ub > 0
    assert stats.get("uncompared_pairs") == lost_ub, (
        "uncompared_pairs does not tell the truth about cap discards"
    )
    # The cap UB counts pair-VIEWS, once per trimmed block — the same
    # convention as pairs_lost_by_block_filtering_ub, and disclosed here.
    # A member sits in several blocks, so the only sound bound on the sum
    # is the total pair-view volume, never a silent zero: at minimum it
    # must at least account for the unique pairs it claims to have lost.
    assert lost_ub >= len(recs) // 2
    # and the retained pairs actually exist — the count is not padding
    assert len(pairs) >= 2


def test_no_cap_no_discard_stat():
    """Cap OFF (the shipped default): nothing trimmed, no discard keys, and
    uncompared_pairs stays its honest 0."""
    recs = _giant_block()
    stats: dict = {}
    _generate_candidate_pairs(recs, None, stats=stats, block_max_size=None)
    assert "block_members_trimmed" not in stats
    assert stats.get("uncompared_pairs", 0) == 0
