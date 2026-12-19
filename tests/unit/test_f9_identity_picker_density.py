"""F9 (D4): the null_identity_share identity picker must judge on the DENSE
naming column, not the shortest name at equal rank.

Measured on the s6 spools (.handoff/I11.nullidentity-d4.md, counts reproduce
the gate outputs to 4 decimals):
  * diffbot company — picker chose `ceoname` (197/3941 populated -> reported
    null_identity_share 0.95 = (3941-197)/3941 exactly) while `fullname` and
    `entityname` are 3941/3941. A CEO name is legitimately sparse; the abort
    was an estimator artifact.
  * linkedin location — `city_name` (43/70 -> 0.386 exactly) over `country_name`
    (70/70). Same artifact: the SHORTEST-NAME tiebreak outranked population.
  * zoominfo experience — {job_title,title} BOTH 7110/7720: real source
    sparsity, estimator correct, threshold is the owner's call. Density must
    NOT change this one.

Fix lineage (F8 family, no new constants, no gate touched): the picker's
tie hierarchy keeps every protective rank pinned by p10 (id-like last, hint
rank, whole-word-before-buried) and only replaces the FINAL shortest-name
tiebreak with: least NULL share first, shortest name among EQUAL shares.
Data-driven only when the judge site passes the shape's rows; every
rows-less call site keeps today's ordering byte-for-byte.
"""

from __future__ import annotations

from src.orchestrator.nodes.load_data import _entity_measures, _identity_column


def _company_rows(n: int, ceoname_every: int) -> list[dict]:
    return [
        {
            "_origin_id": "o",
            "_origin_table": "company",
            "id": i,
            "fullname": f"Company {i}",
            "entityname": f"Ent {i}",
            "ceoname": f"CEO {i}" if i % ceoname_every == 0 else None,
        }
        for i in range(1, n + 1)
    ]


def _state(rows: list[dict], cols: list[str]) -> dict:
    maps = {"thing": {c: c for c in cols}}
    return {
        "extracted_data": {"thing": rows},
        "entity_clusters": {
            "thing": [{"cluster_id": "c0", "record_ids": [f"o:thing:{r['id']}" for r in rows]}]
        },
        "unified_entities": {"thing": []},
        "field_mappings": maps,
        "unmapped_fields": {"thing": []},
    }


class TestPickerPrefersDenseColumn:
    def test_dense_fullname_chosen_over_sparse_ceoname(self):
        # diffbot shape: all three are rank-0 buried `name` columns; the
        # pre-F9 shortest tiebreak picked ceoname (7) over fullname (8).
        rows = _company_rows(100, ceoname_every=20)
        picked = _identity_column({"ceoname", "fullname", "entityname"}, rows)
        assert picked == "fullname", (
            "dense-general must beat sparse-specific; ceoname 5/100 is the "
            "measured diffbot artifact (0.95 abort on 100%-named data)"
        )

    def test_country_name_chosen_over_sparse_city_name(self):
        # linkedin shape: both whole-word rank-0; city_name 43/70 measured.
        rows = [
            {"id": i, "city_name": f"City {i}" if i < 44 else None, "country_name": f"Land {i}"}
            for i in range(1, 71)
        ]
        assert _identity_column({"city_name", "country_name"}, rows) == "country_name"

    def test_measure_judges_zero_on_healthy_corp(self):
        # End-to-end at the judge site: 100 fully-named companies with a
        # sparse ceo column must measure 0.0, not the 0.95 artifact.
        rows = [
            {
                "_origin_id": "o",
                "_origin_table": "company",
                "id": i,
                "fullname": f"Company {i}",
                "ceoname": f"CEO {i}" if i % 20 == 0 else None,
            }
            for i in range(1, 101)
        ]
        m = _entity_measures(_state(rows, ["fullname", "ceoname"]), "thing")
        assert m["null_identity_share"] == 0.0, (
            "gate must judge on fullname (100/100); the ceoname-based 0.95 "
            "is exactly the diffbot abort this fix retires"
        )


class TestProtectiveRankingUntouched:
    def test_equal_share_still_breaks_shortest(self):
        # belt (bench instruction): shortest-name survives ONLY among equal
        # shares — zoominfo {job_title,title} both 7110/7720 keeps `title`.
        rows = [
            {"id": 1, "job_title": "a", "title": "b"},
            {"id": 2, "job_title": "c", "title": "d"},
        ]
        assert _identity_column({"job_title", "title"}, rows) == "title"

    def test_all_hint_columns_null_judges_at_full_strength(self):
        # A genuinely name-less corpus must still scream: density cannot
        # rescue it (all shares equal -> shortest -> share 1.0 measured).
        rows = [{"id": i, "ceoname": None, "fullname": None} for i in range(1, 21)]
        assert _identity_column({"ceoname", "fullname"}, rows) == "ceoname"
        m = _entity_measures(_state(rows, ["fullname", "ceoname"]), "thing")
        assert m["null_identity_share"] == 1.0

    def test_id_like_column_never_wins_on_density(self):
        # p10 pin: a populated company_id must not hide a NULL label —
        # density must not resurrect id-like columns.
        rows = [{"id": i, "company_id": i * 10, "label": None} for i in range(1, 11)]
        assert _identity_column({"company_id", "label"}, rows) == "label"

    def test_rank_and_word_order_untouched_without_rows(self):
        # Every rows-less call site keeps today's ordering exactly.
        f = _identity_column
        assert f({"first_name", "nickname", "username"}) == "first_name"
        assert f({"company_name", "company_id"}) == "company_name"
        assert f({"org_id", "name_id"}) == "name_id"
        assert f({"id", "val"}) is None
        assert f(set()) is None
