"""FIX-39/40/41 at UNIFY time: multi keeps all distinct values, union
combines with provenance and named truncation, hierarchy splits root+branch
behind the F1 guard — and the no-parent-home fallback flags instead of
splitting. Backward compatibility rule: `unified[field]` always still holds
today's survivorship winner, so every pre-existing consumer is untouched.
"""

from __future__ import annotations

import asyncio

from src.mcp_server.tools.unify_entity_group import unify_entity_group_impl


def run(**kw):
    return asyncio.run(unify_entity_group_impl(**kw))


class TestMultiValue:
    def test_multivalue_emits_all_distinct_sorted_keeps_winner(self):
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "contact": "phone-b", "name": "A"},
                {"_origin_id": "o2", "contact": "phone-a", "name": "A"},
                {"_origin_id": "o2", "contact": "phone-b", "name": "A"},
            ],
            field_cardinality={"contact": "multi"},
        )
        unified = result["unified_record"]
        assert "contact" in unified["_multivalue"]
        values = [v["value"] for v in unified["_multivalue"]["contact"]]
        assert values == sorted(values)
        assert set(values) == {"phone-a", "phone-b"}  # deduped by value
        assert {v["origin"] for v in unified["_multivalue"]["contact"]} == {"o1", "o2"}
        # winner still present (backward compat, idempotent re-runs)
        assert unified["contact"] in values

    def test_normalization_registry_dedups_phone_forms(self):
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "phone_contact": "+98 (21) 2222-3333"},
                {"_origin_id": "o2", "phone_contact": "00982122223333"},
            ],
            field_cardinality={"phone_contact": "multi"},
        )
        values = [v["value"] for v in result["unified_record"]["_multivalue"]["phone_contact"]]
        assert len(values) == 1

    def test_list_in_column_expands(self):
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "contact": '["a", "b"]'},
                {"_origin_id": "o2", "contact": "c"},
            ],
            field_cardinality={"contact": "multi"},
        )
        values = {v["value"] for v in result["unified_record"]["_multivalue"]["contact"]}
        assert values == {"a", "b", "c"}


class TestUnionAggregate:
    def test_union_joins_deduped_segments_with_provenance(self):
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "description": "short blurb"},
                {"_origin_id": "o2", "description": "a much longer description of the thing"},
                {"_origin_id": "o2", "description": "short blurb"},
            ],
            field_cardinality={"description": "union"},
        )
        unified = result["unified_record"]
        # deterministic order: longest segment first, then by value
        assert unified["description"] == (
            "a much longer description of the thing\n\n---\n\nshort blurb"
        )
        prov = unified["_aggregate_provenance"]["description"]
        assert prov[0]["segment"] == "a much longer description of the thing"
        assert prov[0]["origin"] == "o2"
        assert {p["origin"] for p in prov} == {"o1", "o2"}

    def test_union_truncates_at_segment_boundary_and_names_drops(self):
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "description": "x" * 100},
                {"_origin_id": "o2", "description": "y" * 90},
                {"_origin_id": "o3", "description": "z" * 10},
            ],
            field_cardinality={"description": "union"},
            aggregate_limits={"description": 100},
        )
        unified = result["unified_record"]
        assert unified["description"] == "x" * 100
        trunc = unified["_aggregate_truncated"]["description"]
        # every dropped segment named (by length/origin), never silent
        assert trunc["dropped_segments"] == 2
        assert trunc["union_chars"] == 100 + 90 + 10 + len("\n\n---\n\n") * 2

    def test_declared_aggregate_without_union_keeps_longest_default(self):
        # Regression pin: "aggregate" class default = today's longest rule.
        result = run(
            cluster_id="c1",
            records=[
                {"_origin_id": "o1", "description": "short"},
                {"_origin_id": "o2", "description": "much longer text"},
            ],
            field_cardinality={"description": "aggregate"},
        )
        assert result["unified_record"]["description"] == "much longer text"
        assert "_aggregate_provenance" not in result["unified_record"] or not result[
            "unified_record"
        ].get("_aggregate_provenance")

    def test_keep_all_and_union_are_known_conflict_rules(self):
        # resolve_policy must not warn-drop them (design §4 migration)
        from src.mcp_server.tools.unify_entity_group import resolve_policy

        assert "union" in resolve_policy("description", {"description": ["union"]})
        assert "keep_all" in resolve_policy("contact", {"contact": ["keep_all"]})


class TestHierarchy:
    def _recs(self):
        return [
            {
                "_origin_id": "o1",
                "name": "Acme Retail",
                "website": "acme.com",
                "city": "Alpha",
                "extra": "v",
            },
            {"_origin_id": "o2", "name": "Acme Retail", "website": "www.acme.com", "city": "Beta"},
            {"_origin_id": "o3", "name": "Acme Retail", "website": "acme.com", "city": "Gamma"},
        ]

    def test_root_plus_branches_with_parent_ids(self):
        cfg = {"enabled": True, "parent_column": "parent_organization_id"}
        result = run(
            cluster_id="root-c",
            records=self._recs(),
            hierarchy=cfg,
        )
        unified = result["unified_record"]
        branches = unified["_hierarchy"]["branches"]
        assert len(branches) == 3  # root is most-complete; one branch per distinct location
        assert {b["city"] for b in branches} == {"Alpha", "Beta", "Gamma"}
        for b in branches:
            assert b["parent_organization_id"] == "root-c"
            assert b["_cluster_id"]  # deterministic id present
        # branch ids deterministic
        again = run(cluster_id="root-c", records=self._recs(), hierarchy=cfg)
        assert [b["_cluster_id"] for b in again["unified_record"]["_hierarchy"]["branches"]] == [
            b["_cluster_id"] for b in branches
        ]

    def test_enumeration_token_disagreement_blocks_split(self):
        recs = self._recs()
        recs[1]["name"] = "Acme Retail II"  # F1: enumeration sibling => not branches
        result = run(
            cluster_id="r", records=recs, hierarchy={"enabled": True, "parent_column": "p"}
        )
        assert "_hierarchy" not in result["unified_record"]

    def test_domain_disagreement_blocks_split(self):
        recs = self._recs()
        recs[2]["website"] = "unrelated-brand.org"
        result = run(
            cluster_id="r", records=recs, hierarchy={"enabled": True, "parent_column": "p"}
        )
        assert "_hierarchy" not in result["unified_record"]

    def test_uniform_locations_are_not_a_hierarchy(self):
        recs = self._recs()
        for r in recs:
            r["city"] = "Alpha"
        result = run(
            cluster_id="r", records=recs, hierarchy={"enabled": True, "parent_column": "p"}
        )
        assert "_hierarchy" not in result["unified_record"]

    def test_no_parent_home_never_splits_but_flags_named(self):
        recs = self._recs()
        result = run(
            cluster_id="r",
            records=recs,
            hierarchy={"enabled": False, "candidate": True, "parent_column": "p"},
        )
        unified = result["unified_record"]
        assert "_hierarchy" not in unified
        flags = unified["_data_quality_flags"]
        assert any("hierarchy candidate collapsed" in f for f in flags)
        # the flag names member/location counts (owner: never a silent fat entity)
        assert any("3" in f for f in flags)
