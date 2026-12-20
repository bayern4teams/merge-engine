"""Compatibility shim (2026-12 wave layer move).

``retry_hints`` is a pure utility; it now lives in ``src.utils`` so that
``src.mcp_server.tools`` may import it without a reverse layer import.
This module re-exports the SAME function objects so isinstance/monkeypatch/
import-path identity keep working for all existing call sites.
"""

from __future__ import annotations

from src.utils.retry_hints import apply_retry_hint, retry_hint, with_retry_hint

__all__ = ["apply_retry_hint", "retry_hint", "with_retry_hint"]
