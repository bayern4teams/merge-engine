#!/usr/bin/env bash
# er-admin.sh — SELF-SERVICE ER registration admin (no ER-team help needed).
#
# Run from this folder (deploy/). Reads ER_API_KEY / ER_BIND_ADDR / ER_PORT
# from .env and calls the admin surface (global key only — X-Registration is
# never used here, per the B6 law).
#
# Onboard a NEW client database:
#   1. Put its connection values in .env under one PREFIX, e.g.
#        JAMEJAM_DB_HOST=...        JAMEJAM_DB_PORT=5432
#        JAMEJAM_DB_USER=...        JAMEJAM_DB_PASSWORD=***
#        JAMEJAM_DB_DATABASE=jamejam
#        JAMEJAM_DB_SCHEMA=public            # client's own schema   (optional)
#        JAMEJAM_DB_ER_SCHEMA=merge_engine   # where er_* ledgers go (optional)
#   2. docker compose --env-file .env up -d api     # loads the new vars
#   3. ./er-admin.sh register jamejam JAMEJAM_DB
#        -> the one-time key prints ONCE and is saved to keys/jamejam.key
#           (mode 600). Hand it to the client out of band, with the guide.
#        -> script verifies live: conformance ok + listed + enabled.
#
# Commands:
#   register <name> <PREFIX>     create + live-verify (name: ^[a-z0-9][a-z0-9_-]{0,63}$)
#   list                         all registrations (no key material, ever)
#   verify  <name>               live conformance re-test through the registration's own stored env names
#   disable <name> | enable <name>
#   rotate  <name>               new key, old dies immediately, saved to keys/<name>.key
#   limits  <name> <json>        e.g. '{"rate_per_min":60,"max_concurrency":4}'
set -euo pipefail
cd "$(dirname "$0")"

# shellcheck disable=SC1091
set -a; . ./.env; set +a
BASE="http://${ER_BIND_ADDR}:${ER_PORT}/v1"
AUTH="X-API-Key: ${ER_API_KEY}"
mkdir -p keys && chmod 700 keys
command -v curl >/dev/null && command -v python3 >/dev/null || { echo "need curl+python3" >&2; exit 1; }

api() { # api <METHOD> <path> [json-body]
  if [ "$#" -ge 3 ]; then
    curl -sS -m 30 -H "$AUTH" -H 'Content-Type: application/json' -X "$1" "${BASE}$2" -d "$3"
  else
    curl -sS -m 30 -H "$AUTH" -X "$1" "${BASE}$2"
  fi
}

rows() { # normalize list/get payload to a JSON array on stdout
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps(d.get("registrations", d) if isinstance(d, dict) else d))'
}

save_key() { # save_key <name> <json>
  printf '%s' "$2" | python3 -c 'import json,sys; sys.stdout.write(json.load(sys.stdin)["api_key"])' > "keys/$1.key"
  chmod 600 "keys/$1.key"
}

cmd=${1:-}; shift || true
case "$cmd" in
register)
  name="$1"; pfx="$2"
  body=$(python3 - "$name" "$pfx" <<'PY'
import json, os, sys
name, p = sys.argv[1], sys.argv[2]
env = {"host": f"{p}_HOST", "port": f"{p}_PORT", "user": f"{p}_USER",
       "password": f"{p}_PASSWORD", "database": f"{p}_DATABASE",
       "schema": os.environ.get(f"{p}_SCHEMA", "public"),
       "er_schema": os.environ.get(f"{p}_ER_SCHEMA", "merge_engine")}
missing = [env[k] for k in ("host", "port", "user", "password", "database") if not os.environ.get(env[k])]
if missing:
    sys.exit(f"missing in .env: {', '.join(missing)}")
print(json.dumps({"name": name, "connection_env": env}))
PY
)
  echo ">> register '${name}'"
  resp=$(api POST /registrations "$body")
  printf '%s' "$resp" | python3 -c 'import json,sys; d=json.load(sys.stdin); c=d.get("conformance",{}); print("conformance_ok:", c.get("ok"), "| missing_tables:", c.get("missing_tables", [])); sys.exit(0 if d.get("api_key") else "REFUSED: no api_key in response (duplicate name -> 409? see detail: "+json.dumps(d.get("detail") or d))'
  save_key "$name" "$resp"
  echo ">> key saved once -> keys/${name}.key (chmod 600; nothing else will ever print it)"
  api GET /registrations | rows | python3 -c "import json,sys; rs=json.load(sys.stdin); m=[r for r in rs if r['name']=='$name']; print('listed:', bool(m), '| enabled:', bool(m and m[0]['enabled']))"
  echo "OK: hand the client keys/${name}.key + docs/ER_CLIENT_GUIDE.md out of band."
  ;;
list)
  api GET /registrations | rows | python3 -c 'import json,sys
for r in json.load(sys.stdin):
    print(r["name"], "enabled=" + str(r["enabled"]), "kind=" + str(r.get("client_kind")))'
  ;;
verify)
  name="$1"
  ce=$(api GET "/registrations/${name}" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["connection_env"]))')
  api POST /registrations/conformance-test "{\"name\": \"${name}\", \"connection_env\": $ce}" \
    | python3 -c 'import json,sys; c=json.load(sys.stdin).get("conformance",{}); print("conformance_ok:", c.get("ok"), "| missing_tables:", c.get("missing_tables", []), "| checked_at:", c.get("checked_at"))'
  ;;
disable) api POST "/registrations/$1/disable" | python3 -m json.tool ;;
enable)  api POST "/registrations/$1/enable"  | python3 -m json.tool ;;
rotate)
  resp=$(api POST "/registrations/$1/rotate-key")
  save_key "$1" "$resp"
  echo "new key -> keys/$1.key (old key dead immediately)"
  ;;
limits)
  api POST "/registrations/$1/limits" "$2" | python3 -m json.tool
  ;;
*)
  sed -n '2,32p' "$0"; exit 1 ;;
esac
