# ruff: noqa: SIM115
import json
import os
import subprocess

os.environ["PGPASSWORD"] = "supersecurepassword"
out = subprocess.run(
    [
        "psql",
        "-h",
        "10.10.9.41",
        "-p",
        "5401",
        "-U",
        "postgres",
        "-d",
        "testdiffbot",
        "-Atc",
        "select table_name from information_schema.tables where table_schema='diffbot' order by 1",
    ],
    capture_output=True,
    text=True,
)
print(out.stdout, out.stderr)
st = json.load(open("/home/bayern/.hermes/cache/scratch/replay_new_wave/state_channels.json"))
print(json.dumps(st["entity_tables"], default=str))
