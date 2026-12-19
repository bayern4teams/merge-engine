"""M1 + M2 layout guards (rule M1: every file has a fixed home; M2: nothing
tracked matches .gitignore).

    python scripts/check_layout.py

M1: every TRACKED file in the repository root must be on ALLOWED_ROOT — the
    list the owner approved on 2026-12-20 (prompt-4 session). Root folders
    (src/, tests/, docs/, scripts/, ...) are unrestricted; only root FILES
    need a home. New root file? Put it in a folder, or get the owner to add
    it here in a commit that says so.
M2: `git ls-files -ci --exclude-standard` must print nothing: a tracked file
    that .gitignore also matches is invisible to `git add` forever (the
    package.json incident in AGENTS.md). Either negate the ignore or stop
    tracking the file — the error text prints both commands.

Exit 0 prints what it checked (D2: a green check must say what it covered).
"""

from __future__ import annotations

import subprocess
import sys

# Owner-approved 2026-12-20 (prompt 4, M1). Every entry has a job:
ALLOWED_ROOT = {
    # documentation (AGENTS.md J1: three readers, three files; + glossary/todo)
    "README.md",
    "AGENTS.md",
    "CLAUDE.md",  # K1: one line pointing at AGENTS.md
    "ARCHITECTURE.md",
    "GLOSSARY.md",
    "TECHNICAL_IMPLEMENTATION.md",
    "TODO.md",  # live task status (AGENTS.md: separate from docs/ on purpose)
    "Branch_Plan.md",  # AGENTS.md branch discipline: the branch spec lives at root
    # build / run
    "Dockerfile",
    "Makefile",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "langgraph.json",
    "arch-lint-baseline.txt",  # lint_arch.py ratchet baseline (shrink-only)
    "mypy-baseline.txt",  # mypy-ratchet baseline (shrink-only)
    # tool configuration dotfiles
    ".dockerignore",
    ".env.example",
    ".gitignore",
    ".graphifyignore",
    ".ignore",
    ".gitleaks.toml",  # B6 scanner config, added 2026-12-20 (owner prompt-4 batch)
    ".lychee.toml",
    ".markdownlint-cli2.jsonc",
    ".mcp.json",
    ".openwikiignore",
    ".pre-commit-config.yaml",
    ".python-version",
    ".vale.ini",
}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def check_m1() -> int:
    root_files = sorted(f for f in _git("ls-files").splitlines() if "/" not in f)
    extra = [f for f in root_files if f not in ALLOWED_ROOT]
    if extra:
        print(f"M1: {len(extra)} tracked root file(s) outside the approved list:")
        for f in extra:
            print(f"  {f}")
        print("Move it to its home folder, or (owner approval) add it to ALLOWED_ROOT here.")
        return 1
    print(f"M1: {len(root_files)} root files, all on the approved list. OK.")
    return 0


def check_m2() -> int:
    both = _git("ls-files", "-ci", "--exclude-standard").splitlines()
    if both:
        print("M2: tracked files that .gitignore also matches (invisible to `git add`):")
        for f in both:
            print(f"  {f}")
        print("Fix either by negating the ignore (`!path` line in .gitignore) or by")
        print("untracking while keeping the file (`git rm --cached <path>`).")
        return 1
    print("M2: no tracked file matches .gitignore. OK.")
    return 0


def main() -> int:
    return check_m1() | check_m2()


if __name__ == "__main__":
    sys.exit(main())
