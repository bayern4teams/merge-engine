"""F1 (diag item (a)): a pair whose ONLY link is a digit-grouped registry id
("816 121 892" vs "816121892") never even co-blocks — token blocking has no
shared token. 44/5052 (norway) and 2/5102 (sirene) truth cross pairs die
exactly there. An atomic (letter-free) multi-token value must also block on
its separator-stripped form — the same agreement
`_same_value_ignoring_separators` measures at comparison time, lifted one
stage earlier.
"""

from __future__ import annotations

from src.mcp_server.tools.resolve_entities import _generate_candidate_pairs


class TestDigitGroupedIdsCoBlock:
    """diag item (a): pairs whose only link is a formatted id must block."""

    def test_spaced_and_bare_ids_share_a_block(self) -> None:
        records = [
            {
                "_origin_id": "enheter",
                "_origin_id_row": "816121892",
                "orgnr": "816121892",
                "navn": "ECO MATERIALS COLLECT AS",
            },
            {
                "_origin_id": "gleif",
                "_origin_id_row": "LEI1",
                "reg_id_value": "816 121 892",
                "legal_name": "RELMO LOGISTIKK OG MONTASJE AS",
            },
        ]
        pairs = _generate_candidate_pairs(records)
        assert len(pairs) == 1, (
            "digit-grouped and bare forms of the same registration number "
            "must co-block — 44/5052 truth cross pairs die at blocking today"
        )

    def test_multi_word_text_does_not_get_a_concatenated_key(self) -> None:
        """The text half stays token-only: 'New York Corp' must NOT co-block
        with 'york newcorp' via concatenation — the concat key is for
        letter-free atomic values only."""
        records = [
            {"_origin_id": "a", "_origin_id_row": "1", "name": "new york corp"},
            {"_origin_id": "b", "_origin_id_row": "2", "name": "yorknewcorp"},
        ]
        pairs = _generate_candidate_pairs(records)
        assert pairs == []

    def test_spaced_phone_digits_still_block(self) -> None:
        records = [
            {"_origin_id": "a", "_origin_id_row": "1", "phone": "+47 22 33 44 55"},
            {"_origin_id": "b", "_origin_id_row": "2", "tel": "4722334455"},
        ]
        pairs = _generate_candidate_pairs(records)
        assert len(pairs) == 1
