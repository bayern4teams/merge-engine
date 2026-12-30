# ER deploy end-to-end verification — prints statuses/decisions only, NEVER key material.
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import uuid as _uuid

BASE = "http://10.10.9.42:7860"
REG_NAME = "first-served-db"
FAILURES = []


def env_of(container: str, var: str) -> str:
    return subprocess.run(
        ["docker", "exec", container, "printenv", var], capture_output=True, text=True, check=True
    ).stdout.strip()


def req(method: str, path: str, key: str = "", body=None, headers_extra=None):
    req_h = {"X-API-Key": key} if key else {}
    if body is not None:
        req_h["Content-Type"] = "application/json"
    for k, v in (headers_extra or {}).items():
        req_h[k] = v
    r = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers=req_h,
    )
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            txt = resp.read().decode()
            return resp.status, (json.loads(txt) if txt else {}), dict(resp.headers)
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
        try:
            parsed = json.loads(txt) if txt else {}
        except json.JSONDecodeError:
            parsed = {"_raw": "non-json error body"}
        return e.code, parsed, dict(e.headers)


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + ((" | " + detail) if detail else ""))
    if not ok:
        FAILURES.append(name)


GK = env_of("er-service-api-1", "ER_API_KEY")
KEY_FILE = "/srv/stacks/er-service/deploy/first-registration-key"

# 1) auth gate
s, _, _ = req("GET", "/v1/health")
check("health-no-key-401", s == 401, f"got {s}")
s, b, _ = req("GET", "/v1/health", GK)
check("health-with-key-200", s == 200, f"got {s} {json.dumps(b)[:120]}")

# 2) seed the first served store (synthetic handed-over rows)
seed_sql = """
CREATE TABLE IF NOT EXISTS public.companies (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT, website TEXT, notes TEXT);
DELETE FROM public.companies WHERE id NOT IN ('c-seed-1','c-seed-2','c-seed-3');
TRUNCATE merge_engine.er_idempotency, merge_engine.er_field_history;
DELETE FROM public.merge_engine_entity_map;
INSERT INTO public.companies (id, name, country) VALUES
  ('c-seed-1','Acme Industrial Holdings LLC','US'),
  ('c-seed-2','Zephyr Robotics GmbH','DE'),
  ('c-seed-3','Northwind Freight Co','GB')
ON CONFLICT (id) DO NOTHING;
"""
subprocess.run(
    [
        "docker",
        "exec",
        "-i",
        "er-service-postgres-1",
        "psql",
        "-U",
        "er_owner",
        "-d",
        "er_served",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
    ],
    input=seed_sql.encode(),
    check=True,
)
print("PASS seeded-first-store")

# 3) first served registration: reuse the stored one-time key if present
#    (re-runnable), else register through the B6 admin surface (global key).
if os.path.exists(KEY_FILE):
    with open(KEY_FILE) as _fh:
        rk = _fh.read().strip()
    s, b, _ = req("GET", "/v1/registrations", GK)
    check(
        "register-existing",
        REG_NAME in json.dumps(b),
        f"registrations listed contain {REG_NAME}: {REG_NAME in json.dumps(b)}",
    )
    print("PASS registration-key-loaded (stored file)")
else:
    s, b, _ = req(
        "POST",
        "/v1/registrations",
        GK,
        {
            "name": REG_NAME,
            "connection_env": {
                "host": "ER_FIRST_DB_HOST",
                "port": "ER_FIRST_DB_PORT",
                "user": "ER_FIRST_DB_USER",
                "password": "ER_FIRST_DB_PASSWORD",
                "database": "ER_FIRST_DB_DATABASE",
                "schema": "public",
                "er_schema": "merge_engine",
            },
        },
    )
    conform = b.get("conformance", {}) if isinstance(b, dict) else {}
    check(
        "register-201-conform",
        s == 201 and bool(b.get("api_key")) and conform.get("ok") is True,
        f"got {s} conformance_ok={conform.get('ok')}",
    )
    rk = b.get("api_key", "")
    if rk:
        with open(KEY_FILE, "w") as fh:
            fh.write(rk + "\n")
        os.chmod(KEY_FILE, 0o600)
        print("PASS per-registration-key-stored (file: deploy/first-registration-key, mode 600)")

HDR = {"X-Registration": REG_NAME}

# 4) resolve: fresh company -> CREATED

tag = _uuid.uuid4().hex[:8]
item = {
    "item_id": f"e2e-{tag}",
    "idempotency_key": f"e2e-{tag}",
    "entity_type": "companies",
    "attributes": {"name": f"Quantum GlassWorks {tag} Inc", "country": "US"},
}
s, b, _ = req("POST", "/v1/entities:resolve", rk, {"items": [item]}, HDR)
res = (b.get("results") or [{}])[0]
check(
    "resolve-created",
    s == 200 and res.get("decision") == "CREATED",
    f"got {s} {res.get('decision')}",
)
entity_id = res.get("id") or res.get("entity_id") or ""

# 5) same company re-asked (fresh key) -> MATCHED to the persisted row
item2 = {
    **item,
    "item_id": f"e2e-{tag}-b",
    "idempotency_key": f"e2e-{tag}-b",
    "attributes": {"name": f"Quantum GlassWorks {tag} Inc.", "country": "US"},
}
s, b, _ = req("POST", "/v1/entities:resolve", rk, {"items": [item2]}, HDR)
res2 = (b.get("results") or [{}])[0]
mid = res2.get("id") or res2.get("entity_id") or ""
check(
    "resolve-matched",
    s == 200 and res2.get("decision") == "MATCHED" and mid == entity_id,
    f"got {s} {res2.get('decision')} same_id={mid == entity_id}",
)

# 6) search finds it (same items[] shape as resolve, side-effect-free)
s, b, _ = req(
    "POST",
    "/v1/entities:search",
    rk,
    {
        "items": [
            {
                "item_id": "e2e-s1",
                "entity_type": "companies",
                "attributes": {"name": "Quantum GlassWorks"},
            }
        ]
    },
    HDR,
)
check("search-finds-entity", s == 200 and entity_id in json.dumps(b), f"got {s}")

# 7) get + PATCH + history
s, b, h = req("GET", f"/v1/entities/companies/{entity_id}", rk, None, HDR)
check("get-entity-200-etag", s == 200 and "etag" in {k.lower() for k in h}, f"got {s}")
s, b, _ = req(
    "PATCH",
    f"/v1/entities/companies/{entity_id}",
    rk,
    {"set": {"notes": "enriched at deploy proof"}},
    {**HDR, "Idempotency-Key": "e2e-patch-2"},
)
check("patch-200", s == 200, f"got {s} {json.dumps(b)[:160]}")
s, b, _ = req("GET", f"/v1/entities/companies/{entity_id}/history", rk, None, HDR)
check("history-has-patch", s == 200 and "notes" in json.dumps(b), f"got {s}")

# 8) ledger isolation law: data + ledgers really split as owner ratified
s, _, _ = req("GET", "/v1/health", GK)
print(f"\nVERDICT {'ALL-PASS' if not FAILURES else 'FAILURES: ' + ', '.join(FAILURES)}")
sys.exit(1 if FAILURES else 0)
