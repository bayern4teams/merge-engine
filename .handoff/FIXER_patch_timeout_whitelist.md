# FIXER PATCH DRAFT — wire `llm.timeout` / `llm.max_retries` from config.yaml to LLMClient (2026-12-19)

**Status:** owner decision 2026-12-19: "No code now — draft the exact patch + test into the handoff for the fixer to apply." Fixer: apply as-is, run the test, commit on a fresh branch off `feat/part1-fixes`.
**Why (issue #6):** the keys exist in `config/config.yaml` (values 180/4 committed at `217169e` after a 60 s/model congestion timeout killed three dependency trees), but they are **never parsed** (`LLMConfig` has no such fields) and **never forwarded** (`_load_llm_config` whitelist). `LLMClient` therefore always uses its 60 s / 2-retry defaults for UI workflows. Config file documents these keys as live — the file lies about its effect.

## Patch A — `src/utils/config_loader.py` (class `LLMConfig`, after `field_mapping_enabled: bool = True`, ~line :92)
```python
    # Issue REALUSER#6: these keys existed in config.yaml but were never
    # parsed or forwarded, so workflow LLM calls always ran client defaults
    # (60 s / 2 retries) — fatal on a congested shared inference host where
    # the dependency-analysis prompt legitimately needs minutes.
    timeout: float = 60.0
    max_retries: int = 2
```

## Patch B — `src/orchestrator/graph.py` (inside `_load_llm_config` return dict, after `"temperature": cfg.llm.temperature,` ~line :1065)
```python
            "timeout": cfg.llm.timeout,
            "max_retries": cfg.llm.max_retries,
```
(Both patches together = the complete fix; `_load_llm_config`'s except-branch needs nothing — defaults already live in `LLMConfig`.)

## Patch C — regression test, `tests/unit/test_llm_config_wiring.py` (new file)
```python
"""REALUSER#6: config.yaml llm.timeout/max_retries must reach the workflow LLM dict.

Pins the wiring that was silently dropped by the _load_llm_config whitelist,
which made a documented config knob dead (dependency-analysis calls died at
the 60 s client default on a congested shared host).
"""
from __future__ import annotations

import textwrap

import pytest

from src.orchestrator.graph import _load_llm_config

_CFG = textwrap.dedent(
    """
    llm:
      provider: openai
      model: test-model
      api_key: test-key
      base_url: http://127.0.0.1:9/v1
      timeout: 180
      max_retries: 4
    """
)


@pytest.fixture()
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
    p.write_text("llm:\n  provider: openai\n  model: m\n  api_key: k\n")
    cfg = _load_llm_config(str(p))
    assert cfg["timeout"] == 60.0   # LLMConfig default
    assert cfg["max_retries"] == 2
```
If `_load_llm_config` is considered private for direct testing, mirror how existing tests import it (grep `tests/` for `_load_llm_config` — several orchestrator tests import private helpers directly); otherwise expose nothing new.

## Acceptance (fixer must verify, not assume)
1. `pytest tests/unit/test_llm_config_wiring.py` green.
2. Start app with current repo `config/config.yaml` (timeout 180), start any workflow, and grep the app log for `Initialized LLMClient` — it MUST read `timeout=180s`. That log line (`src/llm/client.py:135-141`) is the end-to-end pin.
3. `make lint` + `make test` unaffected.

## Notes
- Optional follow-up (owner-visible, decide separately): add `timeout`/`max_retries` to the UI `run_config` override whitelist (`graph.py:803-810`) so per-run overrides are possible too.
- The `except Exception` placeholder branch in `_load_llm_config` also lacks timeout/max_retries — harmless once `LLMConfig` defaults exist (client default equals them), but add them there too if touching that branch.
- Do NOT touch `.env` or print secret values while verifying.
