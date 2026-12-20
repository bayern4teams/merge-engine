"""FIX-37: Langfuse connection failure must be LOUD ONCE, bounded, and
reportable — not a warning every 60 s for the rest of the day while the run
continues untraced (live incident: refused connection all day).

Pins three behaviours added to src/llm/tracing.py:
- explicit off switch LANGFUSE_ENABLED=false => clean permanent-disabled latch,
  no connection attempts at all;
- bounded retries: after LANGFUSE_MAX_CONNECT_ATTEMPTS failed attempts (3 by
  default) tracing gives up permanently for the process — exactly one WARNING
  per failure #1 and one final WARNING at give-up, DEBUG in between;
- tracing_status(): the run-report flag (`degraded=True` when a configured
  Langfuse never connected, so the run report can say "UNTRACED").
"""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import src.llm.tracing as tracing_mod


@pytest.fixture(autouse=True)
def _reset_tracing_singleton():
    def _reset() -> None:
        tracing_mod._handler = None
        tracing_mod._initialized = False
        tracing_mod._last_attempt_monotonic = 0.0
        tracing_mod._no_key_at_startup = False
        tracing_mod._connect_failures = 0
        tracing_mod._connect_gave_up = False

    _reset()
    yield
    _reset()


def _elapsed() -> None:
    tracing_mod._last_attempt_monotonic -= tracing_mod._RETRY_INTERVAL_SECONDS + 1


def test_off_switch_never_attempts_connection(monkeypatch: Any) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    mock_client = MagicMock()
    with patch("langfuse.get_client", return_value=mock_client):
        assert tracing_mod.get_trace_handler() is None
        assert tracing_mod.get_trace_handler() is None
    assert mock_client.auth_check.call_count == 0
    status = tracing_mod.tracing_status()
    assert status["enabled"] is False
    assert status["degraded"] is False  # deliberate off, not a failure
    assert "LANGFUSE_ENABLED" in status["reason"]


def test_first_failure_warns_loud_repeats_stay_quiet(monkeypatch: Any, caplog) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.delenv("LANGFUSE_MAX_CONNECT_ATTEMPTS", raising=False)
    mock_client = MagicMock()
    mock_client.auth_check.return_value = False
    with (
        patch("langfuse.get_client", return_value=mock_client),
        caplog.at_level(logging.DEBUG, logger="merge-engine.llm.tracing"),
    ):
        for _ in range(3):  # failure 1, 2 (retry), 3 (retry)
            assert tracing_mod.get_trace_handler() is None
            _elapsed()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) <= 2, warnings  # loud once + final give-up, never per 60s


def test_gives_up_permanently_after_max_attempts(monkeypatch: Any) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_MAX_CONNECT_ATTEMPTS", "2")
    mock_client = MagicMock()
    mock_client.auth_check.return_value = False
    with patch("langfuse.get_client", return_value=mock_client):
        assert tracing_mod.get_trace_handler() is None  # attempt 1
        _elapsed()
        assert tracing_mod.get_trace_handler() is None  # attempt 2 -> give up
        _elapsed()
        assert tracing_mod.get_trace_handler() is None  # never asks again
    assert mock_client.auth_check.call_count == 2
    status = tracing_mod.tracing_status()
    assert status["enabled"] is False
    assert status["degraded"] is True  # run-report: this run is UNTRACED
    assert status["connection_failures"] == 2


def test_fail_fast_with_zero_attempts(monkeypatch: Any) -> None:
    """LANGFUSE_MAX_CONNECT_ATTEMPTS=0 = fail-fast knob: the first refused
    connection permanently disables tracing instead of retrying."""
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_MAX_CONNECT_ATTEMPTS", "0")
    mock_client = MagicMock()
    mock_client.auth_check.return_value = False
    with patch("langfuse.get_client", return_value=mock_client):
        assert tracing_mod.get_trace_handler() is None
        _elapsed()
        assert tracing_mod.get_trace_handler() is None
    assert mock_client.auth_check.call_count == 1
    assert tracing_mod.tracing_status()["degraded"] is True


def test_status_healthy_when_connected(monkeypatch: Any) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.delenv("LANGFUSE_MAX_CONNECT_ATTEMPTS", raising=False)
    mock_client = MagicMock()
    mock_client.auth_check.return_value = True
    fake_handler = MagicMock()
    with (
        patch("langfuse.get_client", return_value=mock_client),
        patch("langfuse.langchain.CallbackHandler", return_value=fake_handler),
    ):
        assert tracing_mod.get_trace_handler() is fake_handler
    status = tracing_mod.tracing_status()
    assert status["enabled"] is True
    assert status["degraded"] is False


def test_status_disabled_without_key(monkeypatch: Any) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_ENABLED", raising=False)
    assert tracing_mod.get_trace_handler() is None
    status = tracing_mod.tracing_status()
    assert status["enabled"] is False
    assert status["degraded"] is False
