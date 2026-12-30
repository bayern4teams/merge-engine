"""Entry-point regression: `main()` must seed the global server config.

The ER service's global (unregistered) surface and every MCP tool reads
config via ``mcp_server.server._get_config()``, which raises until
``initialize_server()`` has run. No production entry point used to call it
(only tests did), so the deployed ER API 500'd on every authenticated
global-surface request on 10.10.9.42. The HTTP tests never caught it because
they inject the service object directly — this test pins the ENTRY POINT.
"""

from typing import Any

import pytest


def test_main_seeds_global_server_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.main as entry
    import src.mcp_server.server as mcp_server

    monkeypatch.setattr(mcp_server, "_config", None)
    # argv: gradio mode; the stubs below keep main() from binding ports.
    monkeypatch.setattr("sys.argv", ["merge-engine", "--mode", "gradio"])
    started: dict[str, Any] = {}
    monkeypatch.setattr(
        entry, "run_web_ui", lambda *a, **k: started.setdefault("web", a), raising=True
    )

    entry.main()

    assert started.get("web"), "web UI path was not reached"
    # the exact call the ER global surface makes at first request:
    cfg = mcp_server._get_config()
    assert cfg is not None
    assert getattr(cfg, "destination", None) is not None

    monkeypatch.setattr(mcp_server, "_config", None)  # leave no global state
