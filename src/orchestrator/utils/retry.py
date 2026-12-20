"""Compatibility shim — the retry/error taxonomy moved DOWN a layer.

2026-12-20 fix wave: src/mcp_server/* may not import upward from
src/orchestrator/*, and the arch-lint baseline header already named
relocating this pure-utility module into src/utils/ as the sanctioned
shrinkage fix. The classes live in src/utils/retry.py now; this shim keeps
every pre-existing import path working (same class objects — isinstance and
except-clauses across both paths are unaffected). New code must import
src.utils.retry directly.
"""

from src.utils.retry import (
    DataQualityError,
    F,
    MergeEngineError,
    PermanentError,
    TransientError,
    UserInputError,
    _build_wait_strategy,
    classify_exception,
    retry_on_transient,
)

__all__ = [
    "DataQualityError",
    "F",
    "MergeEngineError",
    "PermanentError",
    "TransientError",
    "UserInputError",
    "_build_wait_strategy",
    "classify_exception",
    "retry_on_transient",
]
