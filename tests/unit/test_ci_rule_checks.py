"""Unit tests for scripts/ci_rule_checks.py's J13 pre-existing-commit rule.

The gate decides per-commit whether to charge it for a missing `Docs:` line.
A silent-green regression in that decision (finding: any sibling remote ref
amnesties a commit; SELF_REF unset amnesties everything already pushed) can
only be caught here. Each test builds a tiny repo in tmp_path and plants
remote-tracking refs with `git update-ref` — no remotes needed.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "ci_rule_checks", Path(__file__).resolve().parents[2] / "scripts" / "ci_rule_checks.py"
)
assert _SPEC is not None and _SPEC.loader is not None  # path is fixed above
crc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(crc)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture()
def scratch_repo(tmp_path, monkeypatch):
    """One src/-touching commit with NO Docs: line; returns its sha."""
    monkeypatch.chdir(tmp_path)
    _git("init", "-q", "-b", "main")
    _git("config", "user.email", "t@t")
    _git("config", "user.name", "t")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "thing.py").write_text("x = 1\n")
    _git("add", "-A")
    _git("commit", "-q", "-m", "feat: touch src without a Docs: line")
    return _git("rev-parse", "HEAD").strip()


def _plant_ref(name: str, sha: str) -> None:
    _git("update-ref", f"refs/remotes/origin/{name}", sha)


def test_only_own_branch_carries_commit_is_charged(scratch_repo, monkeypatch):
    """The pushed branch itself must never count as 'another' branch."""
    _plant_ref("feature", scratch_repo)
    monkeypatch.setenv("SELF_REF", "origin/feature")
    assert crc._preexisting(scratch_repo) is False


def test_sibling_remote_branch_carries_commit_is_skipped(scratch_repo, monkeypatch):
    """History another remote branch already carried (merged / fast-forwarded)
    is existing history: skipped by design (prompt 4b)."""
    _plant_ref("feature", scratch_repo)
    _plant_ref("main", scratch_repo)
    monkeypatch.setenv("SELF_REF", "origin/feature")
    assert crc._preexisting(scratch_repo) is True


def test_self_ref_unset_charges_already_pushed_commit(scratch_repo, monkeypatch):
    """The documented manual invocation passes no SELF_REF. Deriving it from
    the current branch must not let a commit sitting on origin/<current>
    amnesty itself — the local pre-push run has to charge it."""
    _plant_ref("main", scratch_repo)  # HEAD is main; the commit is pushed there
    monkeypatch.delenv("SELF_REF", raising=False)
    assert crc._preexisting(scratch_repo) is False


def test_no_remote_refs_at_all_is_charged(scratch_repo, monkeypatch):
    """Local scratch repo (no remote-tracking refs): nothing to skip."""
    monkeypatch.setenv("SELF_REF", "origin/main")
    assert crc._preexisting(scratch_repo) is False
