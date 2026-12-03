"""F1c: declared-mapping projection must ROLE-ALIGN, not rename away the role.

Measured regression (scorecard footnote 19, runs `20261203-1004_f607eeb_
s3febrl` / `20261203-1022_f607eeb_s3geo`, diagnosed from the persisted
er_match_models of both runs): F1's projection projects a declared field
onto its raw DESTINATION-COLUMN name, bypassing the hint vocabulary. The
geo fit's comparison field renamed `name` -> `label` and febrl's renamed
`name` -> `given_name` — every guard keyed on the canonical ROLE (name
caps, partial-name ceilings, discriminating-agreement) silently lost its
target. geo must_not fell 53/55 -> 44/55 (forbidden merges, gate-relevant),
febrl recall 0.999 -> 0.917.

Pinned contract:
  * a declared destination column whose name the hint vocabulary resolves
    (`label`, `given_name` -> `name`) is projected onto the canonical ROLE
    slot — guards keep their target, and pre-F1 scoring is restored;
  * a destination name the vocabulary cannot read (Norwegian `navn`) keeps
    the DECLARED key — the F1 cross-origin intersection fix must not
    regress: two origins declaring the same destination column must still
    land in the same comparison slot;
  * slot collisions keep the existing first-writer-wins chain: role slot,
    else declared key, else the raw name (never dropped).
"""

from __future__ import annotations

from src.mcp_server.tools.resolve_entities import (
    RecordCache,
    _build_comparison_vector,
    _project_to_canonical,
)


class TestRoleAlignment:
    def test_resolvable_destination_name_takes_the_role_slot(self):
        # geo's `label` (declared to `label`) must project onto `name` —
        # exactly where the pre-F1 hint path put it, so the name guards
        # keep their target.
        projected, aliased = _project_to_canonical({"label": "Acme Ltd"}, {"label": "label"})
        assert projected == {"name": "Acme Ltd"}
        assert "name" in aliased  # inferred alignment: stays under the fuzzy cap

    def test_unreadable_destination_name_keeps_the_declared_key(self):
        # gleif's `navn` is invisible to the English vocabulary — the F1
        # intersection fix relies on the declared key surviving verbatim.
        projected, _aliased = _project_to_canonical({"navn": "ACME AS"}, {"navn": "navn"})
        assert projected == {"navn": "ACME AS"}
        assert "name" not in projected

    def test_role_slot_collision_falls_back_to_declared_key(self):
        rec = {"name": "N", "label": "L"}
        mapping = {"name": "name", "label": "label"}
        projected, _aliased = _project_to_canonical(rec, mapping)
        # 'name' takes the role slot by its own declared key; 'label' finds
        # the role occupied and keeps its declared column (never dropped).
        assert projected == {"name": "N", "label": "L"}

    def test_raw_slot_then_declared_keeps_raw_name_last_resort(self):
        # Role taken AND declared key taken -> carry under the raw name,
        # mirroring the hint path's never-drop rule.
        rec = {"label": "first", "etikt": "second"}
        mapping = {"label": "label", "etikt": "label"}
        projected, _aliased = _project_to_canonical(rec, mapping)
        assert projected["name"] == "first"
        assert projected["label"] == "second"


class TestComparisonSpaceRestored:
    def test_geo_shape_vector_key_is_the_role_again(self):
        # The regression exactly: geo pairs must compare on `name`, as the
        # pre-F1 runs did (fitted fields ['ele','lat','lon','name',...]).
        cache = RecordCache({"label": "label", "ele": "ele"})
        v1 = _build_comparison_vector(
            {"label": "Acme Group Ltd", "_origin_id": "a"},
            {"label": "Acme Holdings Ltd", "_origin_id": "b"},
            record_cache=cache,
        )
        assert "name" in v1
        assert "label" not in v1

    def test_gleif_intersection_key_survives(self):
        # F1's win must not regress: two origins, Norwegian destination
        # column, one shared comparison slot.
        cache = RecordCache({"navn": "navn"})
        v1 = _build_comparison_vector(
            {"navn": "ACME AS", "_origin_id": "br"},
            {"namn": "ACME AS", "_origin_id": "cvr"},
            record_cache=RecordCache({"navn": "navn", "namn": "navn"}),
        )
        assert "navn" in v1
