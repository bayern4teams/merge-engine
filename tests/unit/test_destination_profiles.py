"""FIX-38/39/40/43 support: the declarative destination-profile loader.

A destination profile is the ONLY sanctioned place where destination
semantics live (owner law: nothing destination-specific in src/). These
tests pin the loader's contract: strict validation (unknown keys are loud,
never silently ignored — the FIX-18 lesson), most-specific match, and the
lookup helpers every consumer (fan-out caps, union rules, overwrite policy)
keys off.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.utils.destination_profiles import (
    EXAMPLE_PROFILE_DIR,
    aggregate_cap,
    cardinality_kind,
    column_overwrite_policy,
    fan_out_cap,
    load_destination_profiles,
    match_destination,
    parent_link_for,
)

_FULL = {
    "destination_profiles": [
        {
            "name": "acme-hub",
            "match": {"database": "acme_knowledgebase", "schema": "core"},
            "field_cardinality": {
                "contact_channel": "multi",
                "organization.description": "union",
                "organization": "single",
            },
            "normalization": "v1",
            "parent_link": {
                "table": "organization",
                "column": "parent_organization_id",
            },
            "fan_out_cap": 25,
            "aggregate_cap": 8000,
            "overwrite_policy": {
                "default": "preserve",
                "tables": {"audit_log": "overwrite"},
                "columns": {"organization.website": "overwrite"},
            },
        },
        {
            "name": "acme-any-schema",
            "match": {"database": "acme_knowledgebase"},
            "fan_out_cap": 60,
        },
    ]
}


def _write(tmp_path: Path) -> Path:
    import yaml

    p = tmp_path / "profiles.yaml"
    p.write_text(yaml.safe_dump(_FULL), encoding="utf-8")
    return p


def test_example_profiles_ship_and_are_generic():
    """The shipped examples must load, and must carry FICTIONAL destinations
    only (mobin is example data, never an example file name or value)."""
    profiles = load_destination_profiles(EXAMPLE_PROFILE_DIR)
    assert profiles, "example profiles must ship with the loader"
    for prof in profiles:
        assert prof.get("match"), "every example must declare a match block"
        joined = str(prof).lower()
        for banned in ("mobin", "v8_", "company_contact", "company."):
            assert banned not in joined, f"example profile leaks a real destination: {banned}"


def test_match_is_most_specific(tmp_path: Path):
    profiles = load_destination_profiles(_write(tmp_path))
    exact = match_destination(profiles, database="acme_knowledgebase", schema="core")
    assert exact is not None
    assert exact["name"] == "acme-hub"
    loose = match_destination(profiles, database="acme_knowledgebase", schema="other")
    assert loose is not None
    assert loose["name"] == "acme-any-schema"
    assert match_destination(profiles, database="elsewhere", schema="core") is None


def test_field_cardinality_column_beats_table(tmp_path: Path):
    profiles = load_destination_profiles(_write(tmp_path))
    prof = match_destination(profiles, database="acme_knowledgebase", schema="core")
    assert cardinality_kind(prof, "contact_channel") == "multi"
    assert cardinality_kind(prof, "organization", "description") == "union"
    # table-level declaration applies to a column the profile never names
    assert cardinality_kind(prof, "organization", "legal_name") == "single"
    assert cardinality_kind(prof, "unknown_table", "whatever") is None


def test_caps_with_defaults(tmp_path: Path):
    profiles = load_destination_profiles(_write(tmp_path))
    prof = match_destination(profiles, database="acme_knowledgebase", schema="core")
    assert fan_out_cap(prof) == 25
    assert aggregate_cap(prof) == 8000
    loose = match_destination(profiles, database="acme_knowledgebase", schema="nope")
    assert fan_out_cap(loose) == 60
    assert fan_out_cap(None) == 50  # design default: 50
    assert aggregate_cap(prof, default=None) == 8000


def test_overwrite_policy_is_preserve_by_default(tmp_path: Path):
    profiles = load_destination_profiles(_write(tmp_path))
    prof = match_destination(profiles, database="acme_knowledgebase", schema="core")
    # safe-by-default: unmerged better than merged — existing rows win
    assert column_overwrite_policy(prof, "organization", "name") == "preserve"
    assert column_overwrite_policy(None, "organization", "name") == "preserve"
    assert column_overwrite_policy(prof, "organization", "website") == "overwrite"
    assert column_overwrite_policy(prof, "audit_log", "anything") == "overwrite"


def test_parent_link_lookup(tmp_path: Path):
    profiles = load_destination_profiles(_write(tmp_path))
    prof = match_destination(profiles, database="acme_knowledgebase", schema="core")
    link = parent_link_for(prof, "organization")
    assert link is not None
    assert link["column"] == "parent_organization_id"
    assert parent_link_for(prof, "other_table") is None


def test_unknown_key_is_loud(tmp_path: Path):
    bad = {"destination_profiles": [{"match": {"database": "x"}, "fan_out_capp": 10}]}
    import yaml

    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="fan_out_cap"):
        load_destination_profiles(p)


def test_match_block_required(tmp_path: Path):
    bad = {"destination_profiles": [{"name": "homeless", "fan_out_cap": 10}]}
    import yaml

    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="match"):
        load_destination_profiles(p)


def test_bad_kind_rejected(tmp_path: Path):
    bad = {
        "destination_profiles": [
            {"match": {"database": "x"}, "field_cardinality": {"t": "fan-out-ish"}}
        ]
    }
    import yaml

    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="cardinality"):
        load_destination_profiles(p)
