"""FIX-54: arch-lint rule banning destination/source-specific string literals
in src/ (owner law: "app should completely be general, not database specific" —
specifics live in declarative profiles, never in code).

The rule is data-driven: scripts/lint_arch_tokens.yaml lists the banned
destination/source product names plus schema-qualified-name patterns (e.g.
``v8_company.name``). Pre-existing hits ride the existing
arch-lint-baseline.txt ratchet: ZERO NEW violations is the gate, so this file
both proves the check fires on an injected violation and asserts the live tree
has no un-baselined hit.
"""

from __future__ import annotations

import importlib.util
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_lint_arch():
    spec = importlib.util.spec_from_file_location("lint_arch", ROOT / "scripts" / "lint_arch.py")
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lint_arch = _load_lint_arch()

_REGISTRY = textwrap.dedent(
    """
    tokens:
      - acme_dest
      - sourcecorp
    schema_qualified_patterns:
      - '\\b[a-z][a-z0-9]*_schema_v\\d+\\.[a-z_]\\w*\\b'
    """
)


@pytest.fixture
def registry(tmp_path: Path) -> Path:
    p = tmp_path / "tokens.yaml"
    p.write_text(_REGISTRY)
    return p


def _scan(tmp_path: Path, name: str, body: str, registry: Path) -> list[str]:
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    (src / name).write_text(body)
    errors: list[str] = []
    lint_arch.check_no_destination_specific_literals(errors, src_dir=src, registry_path=registry)
    return errors


def test_flags_banned_token_in_string_literal(tmp_path: Path, registry: Path) -> None:
    errors = _scan(
        tmp_path,
        "evil.py",
        'TARGET = "connect to acme_dest and read"\n',
        registry,
    )
    assert errors, errors
    assert "acme_dest" in errors[0]


def test_flags_schema_qualified_literal(tmp_path: Path, registry: Path) -> None:
    errors = _scan(
        tmp_path,
        "evil2.py",
        'SQL = "SELECT id FROM company_schema_v8.person"\n',
        registry,
    )
    assert errors, errors
    assert "schema_v8" in errors[0]


def test_identifier_mention_is_not_a_literal(tmp_path: Path, registry: Path) -> None:
    # Comments and identifiers are not string literals; only literals leak the
    # name into compiled behaviour (docstrings DO count — they ship in the
    # wheel via __doc__ and normalize into shipped artifacts).
    errors = _scan(
        tmp_path,
        "clean.py",
        "# the acme_dest idea\nacme_dest_client = compute(sourcecorp=1)\n",
        registry,
    )
    assert errors == []


def test_generic_literals_pass(tmp_path: Path, registry: Path) -> None:
    errors = _scan(
        tmp_path,
        "ok.py",
        'SCHEMA = "public"\nTABLE = "company"\nSQL = "SELECT id FROM staging.company"\n',
        registry,
    )
    assert errors == []


def test_repo_tree_has_zero_new_violations() -> None:
    """The shipped gate: every hit the real registry finds in the current src/
    tree must already be listed in arch-lint-baseline.txt (zero NEW)."""
    errors: list[str] = []
    lint_arch.check_no_destination_specific_literals(errors)
    baseline = lint_arch.load_baseline()
    new = [e for e in errors if e not in baseline]
    assert not new, "new destination/source-specific literals in src/:\n" + "\n".join(new)


def test_registry_ships_with_known_tokens() -> None:
    """Guard against silently emptying the registry (an empty file silently
    passes everything and reopens FIX-54)."""
    registry_path = ROOT / "scripts" / "lint_arch_tokens.yaml"
    assert registry_path.exists()
    token_res, qual_res = lint_arch.load_token_registry(registry_path)
    assert len(token_res) >= 5
    assert len(qual_res) >= 1
