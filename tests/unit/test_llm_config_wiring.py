"""REALUSER#6 / FIX-18 (=FIX-49): config.yaml llm.timeout/max_retries must reach the workflow LLM dict.

Pins the wiring that was silently dropped by the _load_llm_config whitelist,
which made a documented config knob dead (dependency-analysis calls died at
the 60 s client default on a congested shared host).
"""

from __future__ import annotations

import textwrap

import pytest

import src.utils.config_loader as config_loader
from src.orchestrator.graph import _load_llm_config

_CFG = textwrap.dedent(
    """
    destination:
      type: postgresql
    llm:
      provider: openai
      model: test-model
      api_key: test-key
      base_url: http://127.0.0.1:9/v1
      timeout: 180
      max_retries: 4
    """
)


@pytest.fixture(autouse=True)
def _isolated_platform_overrides(tmp_path, monkeypatch):
    """Keep the test hermetic: never merge a developer's real
    config/platform_overrides.yaml over the fixture file."""
    monkeypatch.setattr(config_loader, "PLATFORM_OVERRIDES_PATH", tmp_path / "no_overrides.yaml")


@pytest.fixture
def cfg_file(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(_CFG)
    return str(p)


def test_timeout_and_max_retries_forwarded(cfg_file):
    cfg = _load_llm_config(cfg_file)
    assert cfg["timeout"] == 180
    assert cfg["max_retries"] == 4


def test_defaults_when_absent(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "destination:\n  type: postgresql\nllm:\n  provider: openai\n  model: m\n  api_key: k\n"
    )
    cfg = _load_llm_config(str(p))
    assert cfg["timeout"] == 60.0  # LLMConfig default
    assert cfg["max_retries"] == 2


def test_load_config_parses_timeout_and_max_retries(cfg_file):
    """The LLMConfig model itself must carry the keys (Patch A) — the
    whitelist forwarding (Patch B) is worthless without them."""
    cfg = config_loader.load_config(cfg_file)
    assert cfg.llm.timeout == 180
    assert cfg.llm.max_retries == 4


def test_client_receives_file_values(cfg_file):
    """End-to-end pin: LLMClient built from the loaded dict must carry the
    file's values, not the client's 60s/2 defaults (REALUSER#6 acceptance
    check #2 was a grep of the 'Initialized LLMClient' log for timeout=180s)."""
    from src.llm.client import LLMClient

    client = LLMClient(_load_llm_config(cfg_file))
    assert client.timeout == 180
    assert client.max_retries == 4
