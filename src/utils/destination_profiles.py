"""Declarative destination profiles (DESIGN_field_cardinality.md §4).

The ONLY sanctioned place where destination-specific merge semantics live
(owner law: the app is general, never database-specific — specifics go in
declarative profiles, never in ``src/`` code or string literals). This
loader is generic: it reads YAML, validates it strictly, and answers the
lookup questions every consumer keys off:

* ``cardinality_kind``      — FIX-38 classifier's S3 signal (highest precedence)
* ``fan_out_cap``           — FIX-39 per-parent multi-value cap (flag, not crash)
* ``aggregate_cap``         — FIX-40 union length cap (else column length)
* ``parent_link_for``       — FIX-41 hierarchy enablement when the destination
                              declares no self-referencing FK
* ``column_overwrite_policy`` — FIX-43 re-run overwrite policy, safe default
                              ``preserve`` (unmerged is better than merged)

Schema (one file, or every ``*.yaml`` in a directory)::

    destination_profiles:
      - name: acme-hub                      # label only
        match: {database: acme, schema: core}   # destination identity, subset-matched
        field_cardinality:                  # table OR table.column -> kind
          contact_channel: multi            # kinds: single|multi|aggregate|union
          organization.description: union
        normalization: v1                   # value-normalization registry version
        parent_link:                        # hierarchy home (FIX-41 fallback path)
          table: organization
          column: parent_organization_id
          branch_home: {table: organization_location, discriminator: location_type}
        fan_out_cap: 50                     # default 50
        aggregate_cap: null                 # null = destination column length
        overwrite_policy:                   # FIX-43, default preserve everywhere
          default: preserve                 # preserve | overwrite
          tables: {audit_log: overwrite}
          columns: {organization.website: overwrite}

Unknown keys raise — a silently-ignored profile key is exactly the failure
mode the ledger records for config.yaml (FIX-18). Example files under
``EXAMPLE_PROFILE_DIR`` carry FICTIONAL destinations only.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, NoReturn

logger = logging.getLogger("merge-engine.destination_profiles")

# Shipped example profiles (data, not code): fictional destinations.
EXAMPLE_PROFILE_DIR = Path("config") / "destination_profiles" / "examples"
DEFAULT_PROFILE_DIR = Path("config") / "destination_profiles"

# Design §4: a per-parent fan-out over this trips the anomaly flag.
DEFAULT_FAN_OUT_CAP = 50

_KINDS = {"single", "multi", "aggregate", "union"}
_OVERWRITE_POLICIES = {"preserve", "overwrite"}
_TOP_KEYS = {
    "name",
    "match",
    "field_cardinality",
    "normalization",
    "parent_link",
    "fan_out_cap",
    "aggregate_cap",
    "overwrite_policy",
}
_MATCH_KEYS = {"database", "schema", "host", "type"}
_OVERWRITE_KEYS = {"default", "tables", "columns"}
_PARENT_LINK_KEYS = {"table", "column", "branch_home"}
_BRANCH_HOME_KEYS = {"table", "discriminator"}


def _fail(profile: Any, msg: str) -> NoReturn:
    raise ValueError(f"destination profile {profile!r}: {msg}")


def _validate(profile: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, dict):
        _fail(profile, "must be a mapping")
    unknown = set(profile) - _TOP_KEYS
    if unknown:
        _fail(
            profile.get("name", "?"),
            f"unknown key(s) {sorted(unknown)} (supported: {sorted(_TOP_KEYS)})",
        )
    match = profile.get("match")
    if not isinstance(match, dict) or not match:
        _fail(profile.get("name", "?"), "requires a non-empty 'match' block (destination identity)")
    bad_match = set(match) - _MATCH_KEYS
    if bad_match:
        _fail(profile.get("name", "?"), f"unknown match key(s) {sorted(bad_match)}")
    fc = profile.get("field_cardinality") or {}
    if not isinstance(fc, dict):
        _fail(profile.get("name", "?"), "field_cardinality must be a mapping")
    for target, kind in fc.items():
        if kind not in _KINDS:
            _fail(
                profile.get("name", "?"),
                f"unknown cardinality kind {kind!r} for {target!r} (valid: {sorted(_KINDS)})",
            )
    cap = profile.get("fan_out_cap")
    if cap is not None and (isinstance(cap, bool) or not isinstance(cap, int) or cap < 1):
        _fail(profile.get("name", "?"), "fan_out_cap must be a positive integer")
    acap = profile.get("aggregate_cap")
    if acap is not None and (isinstance(acap, bool) or not isinstance(acap, int) or acap < 1):
        _fail(profile.get("name", "?"), "aggregate_cap must be a positive integer or null")
    pl = profile.get("parent_link")
    if pl is not None:
        if not isinstance(pl, dict) or not ({"table", "column"} <= set(pl)):
            _fail(profile.get("name", "?"), "parent_link needs table and column")
        if set(pl) - _PARENT_LINK_KEYS:
            _fail(
                profile.get("name", "?"),
                f"unknown parent_link key(s) {sorted(set(pl) - _PARENT_LINK_KEYS)}",
            )
        bh = pl.get("branch_home")
        if bh is not None and (not isinstance(bh, dict) or set(bh) - _BRANCH_HOME_KEYS):
            _fail(
                profile.get("name", "?"), "parent_link.branch_home needs table and/or discriminator"
            )
    op = profile.get("overwrite_policy")
    if op is not None:
        if not isinstance(op, dict):
            _fail(profile.get("name", "?"), "overwrite_policy must be a mapping")
        if set(op) - _OVERWRITE_KEYS:
            _fail(
                profile.get("name", "?"),
                f"unknown overwrite_policy key(s) {sorted(set(op) - _OVERWRITE_KEYS)}",
            )
        if op.get("default", "preserve") not in _OVERWRITE_POLICIES:
            _fail(profile.get("name", "?"), "overwrite_policy.default must be preserve|overwrite")
        for scope in ("tables", "columns"):
            for k, v in (op.get(scope) or {}).items():
                if v not in _OVERWRITE_POLICIES:
                    _fail(
                        profile.get("name", "?"),
                        f"overwrite_policy.{scope}[{k!r}] must be preserve|overwrite",
                    )
    return profile


def load_destination_profiles(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Load and validate profiles from a YAML file or a directory of them.

    ``None`` reads ``DEFAULT_PROFILE_DIR`` when it exists (every ``*.yaml``)
    and returns ``[]`` otherwise — an absent profile dir changes no run."""
    import yaml  # type: ignore[import-untyped]  # C5: reason=PyYAML ships no type stubs; approved=owner (fix-wave 2026-12), 2026-12-20; review=2027-12-20

    p = Path(path) if path is not None else DEFAULT_PROFILE_DIR
    files: list[Path] = []
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.is_file() and f.name.endswith((".yaml", ".yml")))
        # examples/ ship with the loader but are DATA for humans; they are
        # not live profiles unless the caller points at them explicitly.
        files = [f for f in files if not f.name.startswith("example")]
    elif p.is_file():
        files = [p]
    else:
        return []
    profiles: list[dict[str, Any]] = []
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict) or "destination_profiles" not in data:
            _fail(str(f), "top level must be a 'destination_profiles:' list")
        items = data["destination_profiles"]
        if not isinstance(items, list):
            _fail(str(f), "'destination_profiles' must be a list")
        for prof in items:
            profiles.append(_validate(prof))
    return profiles


def match_destination(
    profiles: list[dict[str, Any]],
    *,
    database: str | None,
    schema: str | None,
    host: str | None = None,
    type_: str | None = None,
) -> dict[str, Any] | None:
    """Most-specific profile whose ``match`` block is a subset of the live
    destination identity. A profile matching on more coordinates wins; a
    tie is resolved by file order (validated, not guessed)."""
    identity = {
        "database": (database or "").lower(),
        "schema": (schema or "").lower(),
        "host": (host or "").lower(),
        "type": (type_ or "").lower(),
    }
    best: dict[str, Any] | None = None
    best_specificity = -1
    for prof in profiles:
        spec = 0
        ok = True
        for key, want in (prof.get("match") or {}).items():
            if str(want).lower() != identity.get(key, ""):
                ok = False
                break
            spec += 1
        if ok and spec > best_specificity:
            best, best_specificity = prof, spec
    if best is not None:
        logger.debug(
            "Destination profile '%s' matched (database=%r schema=%r)",
            best.get("name"),
            database,
            schema,
        )
    return best


def profile_for_destination_config(
    profiles: list[dict[str, Any]], destination_config: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Convenience: match against a live destination *connection config*."""
    if not destination_config:
        return None
    return match_destination(
        profiles,
        database=destination_config.get("database"),
        schema=destination_config.get("schema"),
        host=destination_config.get("host"),
        type_=destination_config.get("type"),
    )


# ── lookups every consumer keys off ─────────────────────────────────────


def cardinality_kind(
    profile: dict[str, Any] | None, table: str, column: str | None = None
) -> str | None:
    """S3 declaration: ``table.column`` beats ``table`` beats nothing."""
    if not profile:
        return None
    fc: dict[str, Any] = profile.get("field_cardinality") or {}
    if column is not None and f"{table}.{column}" in fc:
        return str(fc[f"{table}.{column}"])
    value = fc.get(table)
    return None if value is None else str(value)


def fan_out_cap(profile: dict[str, Any] | None, default: int = DEFAULT_FAN_OUT_CAP) -> int:
    return int((profile or {}).get("fan_out_cap", default) or default)


def aggregate_cap(profile: dict[str, Any] | None, default: int | None = None) -> int | None:
    value = (profile or {}).get("aggregate_cap", default)
    return None if value is None else int(value)


def parent_link_for(profile: dict[str, Any] | None, table: str) -> dict[str, Any] | None:
    pl = (profile or {}).get("parent_link")
    if pl and pl.get("table") == table:
        link: dict[str, Any] = dict(pl)
        return link
    return None


def column_overwrite_policy(profile: dict[str, Any] | None, table: str, column: str) -> str:
    """'overwrite' only where the profile opted the column (or its table) in;
    everything else preserves the destination's existing value."""
    op: dict[str, Any] = (profile or {}).get("overwrite_policy") or {}
    cols: dict[str, Any] = op.get("columns") or {}
    if f"{table}.{column}" in cols:
        return str(cols[f"{table}.{column}"])
    tables: dict[str, Any] = op.get("tables") or {}
    if table in tables:
        return str(tables[table])
    return str(op.get("default", "preserve"))
