"""CI rule checks for AGENTS.md rules C4 and J13 (cheap, K4-style).

    python scripts/ci_rule_checks.py stub-markers <base> <head>
        C4: fail when the change adds `TODO` or `FIXME` (whole word) to the
        project's source (src/**, so tests and docs are out of scope; that is
        where behaviour lives). `ponytail:` comments are allowed (C4).
        `XXX` is deliberately NOT matched: it is real data (ISO 4217 "no
        currency"). Only ADDED lines are checked, so existing markers cannot
        block CI; how many exist today is printed either way.

    python scripts/ci_rule_checks.py docs-line <base> <head>
        J13: fail when a non-merge commit in <base>..<head> touches src/**
        and its message has no line starting `Docs:` (e.g.
        `Docs: none, internal refactor`). Failure output shows the expected
        line and how to add it (`git commit --amend` before pushing).
        A commit that ANOTHER remote branch already carries is existing
        history (fast-forwarded or merged work pushed once under its own
        branch's rule-check) and is skipped; only commits this push is
        the first to publish are charged. Pass the pushed branch's own ref
        in env SELF_REF (e.g. `origin/chore/agent-setup`) so it does not
        count as "another" branch after the push updated it; when SELF_REF
        is unset it is derived from the current branch, so a local pre-push
        run charges its own already-pushed commits.

    python scripts/ci_rule_checks.py exception-lines <base> <head>
        C5: fail when the change ADDS a line carrying an exception marker
        (a noqa comment, a mypy type-ignore, a pytest skip/skipif/xfail
        marker, or a pytest skip call) into any .py file unless the SAME
        line also carries the C5 annotation:
            C5: reason=<text>; approved=<who, YYYY-MM-DD>; review=<YYYY-MM-DD>
        Existing markers never block (count printed for the record); only
        what this change adds is charged.

    removed-tests <base> <head>
        L1: list the `def test_...` functions the change REMOVES. Any removal
        needs a commit message in the range with a line starting `C5:`
        giving the reason and approval. An agent quietly deleting a test to
        make CI green is exactly what this catches — the line stays in the
        record either way, so reviewers see it.

    assert-tests <base> <head>
        L4 (the part ruff's PT rules do not cover): every test function in
        the .py files this change adds or edits must contain real check
        evidence — an assert statement, a pytest.raises/fail/skip/xfail/
        importorskip call, or a `# C5:` exception comment on its def line.
        Charged per touched FILE, so editing one old file makes its weak
        tests visible (that is the point; the C5 comment is the exit).

Exit 0 with a clear notice when <base> is not a commit we can diff against
(new branch, force-push, shallow fetch): a CI that goes red for something
nobody can fix trains everyone to ignore the red badge (audit.yml's lesson).
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

# The project's source for both checks (C4/J13 share the scope, per prompt 4b).
SCOPE = "src/"
_MARKER_RE = re.compile(r"\b(TODO|FIXME)\b")
_ZERO_SHA = "0" * 40


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return done.stdout


def _exists(rev: str) -> bool:
    return (
        subprocess.run(
            ["git", "cat-file", "-e", f"{rev}^{{commit}}"],
            capture_output=True,
        ).returncode
        == 0
    )


def _existing_marker_count() -> int:
    """How many markers exist today in scope (report, never block)."""
    try:
        out = _git("grep", "-nE", r"\b(TODO|FIXME)\b", "--", SCOPE)
    except subprocess.CalledProcessError:  # git grep exits 1 on no match
        return 0
    return len([line for line in out.splitlines() if line.strip()])


def stub_markers(base: str, head: str) -> int:
    print(f"C4 stub-marker check: added lines in {SCOPE} between {base[:8]} and {head[:8]}")
    print(f"  markers already in scope today (not blocking): {_existing_marker_count()}")
    if not base or base == _ZERO_SHA or not _exists(base):
        print(
            "  base commit not available (new branch or shallow fetch) — nothing to compare; passing."
        )
        return 0
    diff = _git("diff", "--unified=0", f"{base}..{head}", "--", SCOPE)
    offenders: list[str] = []
    current_file = ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("+") and not line.startswith("+++") and _MARKER_RE.search(line):
            offenders.append(f"{current_file}: {line[1:].strip()[:120]}")
    if offenders:
        print(f"\n  {len(offenders)} added TODO/FIXME marker(s) in {SCOPE} (rule C4):")
        for o in offenders:
            print(f"    {o}")
        print("\n  C4 forbids TODO/FIXME for missing behaviour. Implement it, or — if the")
        print("  code works and you are naming a known limit — use a `ponytail:` comment")
        print("  naming the limit and the upgrade path.")
        return 1
    print("  no added TODO/FIXME markers. OK.")
    return 0


def _self_ref() -> str | None:
    """The ref of the branch being checked (post-push CI: SELF_REF; local
    run: origin/<current branch>). None when undecidable (detached HEAD with
    no SELF_REF) — then nothing may be skipped, or a commit would amnesty
    itself through a ref nobody named."""
    ref = os.environ.get("SELF_REF", "").strip()
    if ref:
        return ref
    try:
        branch = _git("symbolic-ref", "--short", "HEAD").strip()
    except subprocess.CalledProcessError:  # detached HEAD (CI checkout)
        return None
    return f"origin/{branch}"


def _preexisting(sha: str) -> bool:
    """True when a remote branch OTHER than the pushed one already carries
    this commit: from the repo's point of view it is existing history, and
    J13 must not charge for it (prompt 4b: 'only new commits are checked,
    so existing history does not block CI'). SELF_REF names the pushed
    branch, which post-push contains everything and must not count."""
    self_ref = _self_ref()
    if self_ref is None:
        return False
    try:
        refs = _git("branch", "-r", "--contains", sha).splitlines()
    except subprocess.CalledProcessError:  # no remote refs at all (local scratch repo)
        return False
    others = [
        line.split()[0] for line in refs if line.strip()
    ]  # drop leading spaces and "-> origin/main" arrows
    return any(ref != self_ref for ref in others)


def docs_line(base: str, head: str) -> int:
    print(f"J13 Docs:-line check: non-merge commits in {base[:8]}..{head[:8]}")
    if not base or base == _ZERO_SHA or not _exists(base):
        print(
            "  base commit not available (new branch or shallow fetch) — nothing to compare; passing."
        )
        return 0
    commits = _git("rev-list", "--no-merges", f"{base}..{head}").split()
    offenders: list[str] = []
    checked = 0
    skipped_existing = 0
    for sha in commits:
        files = _git("show", "--name-only", "--format=", sha).splitlines()
        if not any(f.startswith(SCOPE) for f in files):
            continue
        if _preexisting(sha):
            skipped_existing += 1
            continue
        checked += 1
        message = _git("log", "-1", "--format=%B", sha)
        if not any(line.startswith("Docs:") for line in message.splitlines()):
            short = sha[:8]
            subject = message.splitlines()[0] if message.splitlines() else ""
            offenders.append(f'  {short} "{subject}" touches {SCOPE} but has no `Docs:` line')
    if skipped_existing:
        print(
            f"  skipped {skipped_existing} {SCOPE}-touching commit(s) already carried by "
            "another remote branch (existing history — never charged)."
        )
    if not checked and skipped_existing:
        # A run that charged nothing must not read as a run that checked
        # everything: a second remote ref (WIP push, mirror) amnesties every
        # commit in range, and the green badge would claim a check that
        # never happened.
        print(
            f"  WARNING: J13 charged NOTHING this run — {skipped_existing} commit(s) "
            "skipped as pre-existing. Verify that is really existing history."
        )
    if offenders:
        print(f"\n  {len(offenders)} of {checked} {SCOPE}-touching commit(s) missing the J13")
        print("  docs decision line. Add one line anywhere in the commit message, e.g.:")
        print("      Docs: none, internal refactor")
        print("      Docs: TECHNICAL_IMPLEMENTATION.md, Workflows")
        print("  Before pushing, amend:  git commit --amend   (then force-push this branch)")
        for o in offenders:
            print(o)
        return 1
    print(f"  {checked} {SCOPE}-touching commit(s), all carry a Docs: line. OK.")
    return 0


# ---------------------------------------------------------------------------
# Prompt-4 guards: C5 (exception annotations), L1 (removed tests), L4
# (tests without an assertion). Same base/head contract as the checks above.
# ---------------------------------------------------------------------------

# Lines matching _EXCEPTION_RE must also match _C5_ANNOTATION_RE on the same
# line (prompt 4: "fails unless the SAME line carries" the C5 text).
_EXCEPTION_RE = re.compile(
    r"#\s*noqa|type:\s*ignore|@pytest\.mark\.(skip|skipif|xfail)\b|pytest\.skip\("
)
_C5_ANNOTATION_RE = re.compile(r"C5:\s*reason=[^;]+;\s*approved=[^;]+;\s*review=\d{4}-\d{2}-\d{2}")
_PY_SCOPE = ("src/", "tests/", "scripts/")


def _base_unusable(base: str, rule: str) -> bool:
    """Shared guard: an unreachable base must pass with a notice (see docstring)."""
    if not base or base == _ZERO_SHA or not _exists(base):
        print(
            "  base commit not available (new branch or shallow fetch) — nothing to compare; passing."
        )
        return True
    return False


def exception_lines(base: str, head: str) -> int:
    print(f"C5 exception-line check: added exception markers between {base[:8]} and {head[:8]}")
    if _base_unusable(base, "C5"):
        return 0
    diff = _git("diff", "--unified=0", f"{base}..{head}", "--", *_PY_SCOPE)
    offenders: list[str] = []
    current_file = ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            if not current_file.endswith(".py"):
                current_file = ""
        elif line.startswith("+") and not line.startswith("+++"):
            if current_file and _EXCEPTION_RE.search(line) and not _C5_ANNOTATION_RE.search(line):
                offenders.append(f"{current_file}: {line[1:].strip()[:140]}")
    if offenders:
        print(
            f"\n  {len(offenders)} added exception marker(s) without the C5 annotation (rule C5):"
        )
        for o in offenders:
            print(f"    {o}")
        print("\n  Every exception needs, on the SAME line, e.g.:")
        print(
            "      # noqa: E402  # C5: reason=circular import; approved=<who>, 2026-12-20; review=2027-06-20"
        )
        return 1
    print("  no added exception markers lacking the C5 annotation. OK.")
    return 0


def removed_tests(base: str, head: str) -> int:
    print(f"L1 removed-test check: `def test_` lines removed between {base[:8]} and {head[:8]}")
    if _base_unusable(base, "L1"):
        return 0
    diff = _git("diff", "--unified=0", f"{base}..{head}", "--", "tests/")
    removed: list[str] = []
    current_file = ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("-") and not line.startswith("---"):
            m = re.match(r"\s*(?:async\s+)?def\s+(test_\w+)", line[1:])
            if m:
                removed.append(f"{current_file}::{m.group(1)}")
    # A renamed test also shows as a removal; the approved commit-message line
    # covers both cases, and the printed list lets a reviewer re-check.
    if not removed:
        print("  no test functions removed. OK.")
        return 0
    print(f"  {len(removed)} test function(s) removed by this change:")
    for r in removed:
        print(f"    {r}")
    commits = _git("rev-list", "--no-merges", f"{base}..{head}").split()
    approved = [
        sha[:8]
        for sha in commits
        if any(
            line.startswith("C5:") for line in _git("log", "-1", "--format=%B", sha).splitlines()
        )
    ]
    if approved:
        print(f"  commit(s) carry the required C5: line ({', '.join(approved)}) — passing.")
        return 0
    print("\n  L1: a test must never be weakened, skipped or deleted to make it pass.")
    print("  If a test and the spec genuinely disagree, stop and ask; the approved")
    print("  removal needs a commit-message line starting `C5:` with reason + approval.")
    return 1


_CHECK_CALLS = ("pytest.raises", "pytest.fail", "pytest.skip", "pytest.xfail", "importorskip")


def _call_name(node: ast.Call) -> str:
    """Dotted name of a call target (Name, or any depth of .attr chain)."""
    parts: list[str] = []
    cur = node.func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def _has_check_evidence(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name = _call_name(node)
            # assert_*(...) helper calls count: the check exists, it just
            # lives one level down (tests/part1 scoring helpers do this).
            last = name.rsplit(".", 1)[-1]
            if last.startswith("assert_") or any(name.endswith(s) for s in _CHECK_CALLS):
                return True
    return False


def assert_tests(base: str, head: str) -> int:
    print(f"L4 assertion check: test files added/edited between {base[:8]} and {head[:8]}")
    if _base_unusable(base, "L4"):
        return 0
    files = [
        f
        for f in _git("diff", "--name-only", "--diff-filter=AM", f"{base}..{head}").splitlines()
        if f.startswith("tests/") and f.endswith(".py")
    ]
    if not files:
        print("  no test files touched. OK.")
        return 0
    weak: list[str] = []
    for f in files:
        try:
            source = _git("show", f"{head}:{f}")
        except subprocess.CalledProcessError:  # deleted after being added in-range
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            weak.append(f"{f}: does not parse ({exc.msg})")
            continue
        lines = source.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("test_"):
                continue
            # A `# C5:` comment on the def line or in the comment block
            # directly above its decorators excuses it.
            start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            while start > 1 and lines[start - 2].lstrip().startswith("#"):
                start -= 1
            ctx = " ".join(lines[start - 1 : node.body[0].lineno - 1 if node.body else start])
            if "C5:" in ctx:
                continue
            if not _has_check_evidence(node):
                weak.append(f"{f}:{node.lineno}: {node.name} has no assert/pytest.raises/fail")
    if weak:
        print(
            f"\n  {len(weak)} test function(s) without check evidence in touched files (rule L4):"
        )
        for w in weak:
            print(f"    {w}")
        print("\n  Add a real assertion, or — only when the check genuinely lives")
        print(
            "  elsewhere — a `# C5: reason=...; approved=...; review=...` comment on the def line."
        )
        return 1
    print(f"  {len(files)} touched test file(s), every test function has check evidence. OK.")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] not in (
        "stub-markers",
        "docs-line",
        "exception-lines",
        "removed-tests",
        "assert-tests",
    ):
        print(__doc__)
        return 2
    base, head = argv[1], argv[2]
    return {
        "stub-markers": stub_markers,
        "docs-line": docs_line,
        "exception-lines": exception_lines,
        "removed-tests": removed_tests,
        "assert-tests": assert_tests,
    }[argv[0]](base, head)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
