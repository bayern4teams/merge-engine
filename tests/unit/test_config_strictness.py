"""FIX-18 (learnings #36): unknown keys in config.yaml must no longer be silently
swallowed.

`extra='ignore'` (Pydantic's default) made a typo'd or removed knob — e.g. the
`llm.timeout`/`llm.max_retries` that were dead keys for a whole run (REALUSER#6)
— indistinguishable from a working one. The fix keeps loading lenient (a typo
must not brick the app) but LOUD: load_config() logs a warning naming every
unknown key under a known section, and every unknown top-level section that is
not a documented raw-consumed section (splink: is read via
load_raw_config_dict by splink_workbench, so warning on it would lie).
"""

from __future__ import annotations

import logging
import textwrap
from typing import Any

import pytest

import src.utils.config_loader as config_loader

_LOGGER = "merge-engine.utils.config_loader"

_BASE = textwrap.dedent(
    """
    destination:
      type: postgresql
    llm:
      provider: openai
      model: m
      api_key: k
    """
)


@pytest.fixture(autouse=True)
def _isolated_platform_overrides(tmp_path, monkeypatch):
    monkeypatch.setattr(config_loader, "PLATFORM_OVERRIDES_PATH", tmp_path / "no_overrides.yaml")


def _write(tmp_path, extra: str = "") -> str:
    p = tmp_path / "config.yaml"
    p.write_text(_BASE + extra)
    return str(p)


def _warnings(tmp_path, extra: str) -> list[str]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config_loader, "PLATFORM_OVERRIDES_PATH", tmp_path / "no_overrides.yaml")
        logger = logging.getLogger(_LOGGER)
        records: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record)

        handler = _Capture()
        logger.addHandler(handler)
        logger.setLevel(logging.WARNING)
        try:
            config_loader.load_config(_write(tmp_path, extra))
        finally:
            logger.removeHandler(handler)
    return [r.getMessage() for r in records if r.levelno >= logging.WARNING]


def test_unknown_key_under_known_section_warned(tmp_path):
    msgs = _warnings(tmp_path, "  max_tokens: 999\n")
    joined = "\n".join(msgs)
    assert "max_tokens" in joined, msgs
    assert "llm" in joined, msgs


def test_unknown_section_warned(tmp_path):
    msgs = _warnings(tmp_path, "\nlegacy_pipeline:\n  enabled: true\n")
    joined = "\n".join(msgs)
    assert "legacy_pipeline" in joined, msgs


def test_splink_section_does_not_warn(tmp_path):
    """splink: is deliberately consumed raw by splink_workbench (via
    load_raw_config_dict) — calling it unknown would be a false alarm."""
    msgs = _warnings(tmp_path, "\nsplink:\n  pair_budget: 600000\n")
    assert not msgs, msgs


def test_clean_config_warns_nothing(tmp_path):
    assert _warnings(tmp_path, "  timeout: 180\n  max_retries: 4\n") == []


def test_alias_key_is_known(tmp_path):
    """`destination: {schema: ...}` validates via the DestinationConfig alias —
    the unknown-key check must agree with what validation itself accepts."""
    assert _warnings(tmp_path, "\ndestination:\n  type: postgresql\n  schema: myschema\n") == []


def test_load_does_not_raise_on_unknown_keys(tmp_path):
    """Loud, not fatal: a typo must warn, not brick the app (fixer contract —
    the ledger asked for 'loud warning or error'; warning chosen deliberately
    so a stale overlay from another machine cannot take the UI down)."""
    cfg: Any
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config_loader, "PLATFORM_OVERRIDES_PATH", tmp_path / "none.yaml")
        cfg = config_loader.load_config(_write(tmp_path, "\nzzz:\n  a: 1\n"))
    assert cfg.llm.model == "m"
