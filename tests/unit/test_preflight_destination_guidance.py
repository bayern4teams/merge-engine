"""FIX-47/FIX-46: preflight destination guidance (issue #3 chicken-egg, issue #2 auth).

RED tests first, per the wave protocol:
- the writable probe must CREATE SCHEMA IF NOT EXISTS inside its rolled-back
  transaction (a missing target schema is NOT a missing privilege; the probe
  used to fail with "schema does not exist" and report it as unwritable);
- an authentication failure must be reported with credential guidance, not as
  a raw exception class dump (issue #2: operators confused destination creds
  with origin creds).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest


def _fake_psycopg2(cursor: MagicMock, conn: MagicMock):
    psycopg2 = MagicMock()
    psycopg2.connect.return_value = conn
    conn.cursor.return_value.__enter__ = MagicMock(return_value=cursor)
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    return psycopg2


class TestWritableProbeCreatesMissingSchema:
    def test_probe_creates_schema_if_not_exists_then_rolls_back(self) -> None:
        from src.orchestrator.nodes import preflight as pf

        cursor = MagicMock()
        conn = MagicMock()
        psycopg2 = _fake_psycopg2(cursor, conn)
        cfg = {
            "host": "h",
            "port": 5432,
            "user": "u",
            "password": "p",
            "database": "d",
            "schema": "v8_x",
        }

        with patch.dict("sys.modules", {"psycopg2": psycopg2}):
            pf._probe_postgres_writable(cfg)

        executed = [call.args[0] for call in cursor.execute.call_args_list]
        assert any("CREATE SCHEMA IF NOT EXISTS" in sql and "v8_x" in sql for sql in executed), (
            f"probe never creates the missing schema: {executed}"
        )
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()


class TestAuthFailureGetsCredentialGuidance:
    @pytest.mark.asyncio
    async def test_reachable_auth_error_names_credentials(self) -> None:
        from src.orchestrator.nodes import preflight as pf

        state = {
            "origins": [
                {
                    "id": "pg1",
                    "type": "postgres",
                    "host": "h",
                    "user": "u",
                    "password": "x",
                    "database": "d",
                }
            ],
            "destination": {
                "type": "postgres",
                "host": "h",
                "user": "svc",
                "password": "y",
                "database": "d",
                "schema": "s",
            },
            "llm_config": {"provider": "openai", "model": "m"},
        }

        def auth_fail(db_type: str, cfg: dict[str, Any]) -> None:
            raise Exception('FATAL:  password authentication failed for user "svc"')

        def ok_writable(db_type: str, cfg: dict[str, Any]) -> None:
            return None

        with (
            patch.object(pf, "_probe_reachable", side_effect=auth_fail),
            patch.object(pf, "_probe_writable", side_effect=ok_writable),
            patch.object(pf, "_probe_llm"),
        ):
            result = await pf.preflight(state)

        checks = {c["name"]: c for c in result["preflight_report"]["checks"]}
        detail = checks["destination reachable"]["detail"].lower()
        assert "credential" in detail, checks["destination reachable"]
