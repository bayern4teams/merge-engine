# C5 exception ledger (pre-existing exceptions, accepted 2026-12-20)

Rule C5 says every exception carries `C5: reason=...; approved=...; review=...`
next to it. The CI guard (`scripts/ci_rule_checks.py exception-lines`) charges
only lines a change ADDS — that is the rule's teeth. This file is the record
for what already existed on 2026-12-20, accepted as-is by the owner in the
prompt-4 batch ("List them as C5 exceptions in docs, enforce on new lines
only"). Counts are from that day; anyone touching one of these lines must
bring it up to the full inline form then and there, so this list shrinks.

| kind | count | where | notes |
|---|---|---|---|
| `noqa` | 53 | src/ 5, tests/ 44, scripts/ 4 | all carry a free-text reason; approvals/dates not retro-recorded |
| `type: ignore` | 60 | src/ 31, tests/ 28, scripts/ 1 | all carry a reason; 2 are blanket `type: ignore` (tests/integration/test_config_resolution.py:233,241-242, tests/unit/test_connectors.py:55,64) — tighten to `[<code>]` when touched |
| `@pytest.mark.xfail` | 49 | tests/part1 only | all `strict=True` with a defect-naming `reason=`; they flip to XPASS=failure when fixed |
| `pytest.skip(...)` calls | 24 | tests/part1 14, tests/eval 5, tests/unit(splink) 0, harness 5 | env-gated (docker/mongo/dataset absent); the two "waived by the lead" skips in test_p20_acceptance.py need a real date if touched |
| `skipif` / `importorskip` | 19 | tests/unit splink files, tests/part1 harness | optional-dependency guards |

## L4 exceptions (14 test functions without a direct assert)

These pass L4 only via the per-function `# C5: L4 exception` comment now on
their def line (inserted 2026-12-20, review 2027-12-20). The check lives in
the design, not in an assert statement:

- no-raise smoke tests — the outcome IS the absence of an exception:
  `test_p13_acceptance.py::test_3b/3d`, `test_p15_attack.py::test_band_fields/
  test_gate_payload` (json.dumps succeeding), `test_p17_attack.py::
  test_pure_function_issues_no_connector_calls`, `test_d4_acceptance.py::
  test_b_planted..._is_not_a_crash`, `test_splink_compat_common.py::
  test_check_splink_passes...`, `test_splink_model.py::test_check_passes...`
- helper-assert tests — checks live one level down in `_approx_eq()`:
  `test_p19_acceptance.py::test_2a/2b/2c/3a`
- informational-by-design tests (docstrings say so): `test_p14_acceptance.py::
  test_6d_report_comment_mentions_nonfatal`, `test_pre_d2_acceptance.py::
  test_informational_digit_variants`

## Exceptions ADDED by chore/tests-and-housekeeping (2026-12-20, all inline C5)

- `tests/unit/test_llm_client.py` ×5 (same fixture param): `# noqa: PT019`
  — ruff misreads an autouse+yield fixture that IS used in the body.
- `tests/unit/test_phase_m_resilience.py`: `# noqa: PT012` — the `raise`
  must stay inside `atomic()` (its `__exit__` is the rollback under test),
  so the `with` cannot collapse.
- 5 pre-existing blanket `type: ignore` lines got exact mypy codes
  (verified against live `mypy` output) plus inline C5 notes:
  `test_config_resolution.py:233,241-242` (`arg-type`),
  `test_connectors.py:55,64` (`abstract, call-arg`).
- `pyproject.toml` per-file-ignores `PT` for `src/**` + `scripts/**`
  (PT targets pytest files; 4 measured false positives e.g. PT028 on
  FastAPI route params).
- `tests/part1/conftest.py` ledger: the 27 base-316c041 strict xfails
  above (block-level C5 note).
- `docs/archive/TECHNICAL_REPORT_2026-09-26.md`: file-scoped
  `markdownlint-disable-file MD056` (3 malformed tables inside archived
  measured content; rewriting evidence is forbidden).
- `.gitleaks.toml`: 8 allowlisted history hits, each with its verified
  reason inside the file.

Root-caused INSTEAD of marked (2026-12-20, owner: "root-cause both"):

- `test_p18_acceptance.py::test_cfg_files_discovered_on_disk` now scans
  git-TRACKED config files (its docstring's actual claim) instead of the
  disk, which tripped on runtime-written local profiles.
- `test_d1_attack.py::...disagree[20]` XPASS: not a state leak. The test
  scrapes VOCAB/WTS weights from `docs/**/*.md` at import, so mid-branch
  doc edits once moved the 9-typo score into the WEAK band and dissolved
  the cliff (strict-XPASS). The committed final tree xfails
  deterministically (standalone × 4 hash seeds + a clean full-directory
  run). The attack corpus is frozen D1 evidence — NOT rewritten; the
  brittleness is recorded in docs/LESSONS.md.

## L7 follow-ups recorded here rather than silently dropped

- RESOLVED 2026-12-20: `check.py test` now runs ALL of tests/part1
  (owner decision, prompt-4 Q&A). It surfaced 27 failures that fail
  IDENTICALLY on base 316c041 (machine-checked against a clean worktree
  of that commit); the tier is documented "implemented, unverified" in
  `docs/plans/part1/LOCAL_VERIFY.md`. Owner chose strict-xfail over a
  narrower gate: they run as strict xfails, listed in
  `tests/part1/conftest.py::_PREEXISTING_BASE_316C041` (26 lines;
  test_d1_attack's p14_6c gate is excluded — see the note in that file).
  Fixing the code flips one to XPASS(strict) = a loud
  failure telling you to delete its line here. Trim-only list.
- Python has no dependency lockfile (M2): `requirements.txt` is GENERATED
  from `pyproject.toml` with `>=` ranges; CI installs the same way. Decided
  2026-12-20: out of scope for this prompt; revisit with a pip-compile/uv
  lock decision. The frontend `package-lock.json` is committed.

## Fix-wave 2026-12 exception markers (annotated in-place, 2026-12-20)

The C5 range scan on the feat/part1-fixes merge (8897a8c..HEAD) surfaced 8
exception markers added somewhere inside the 37-commit fix-wave range; each
now carries the full same-line C5 annotation. Reasons: (a) `import yaml`
no-stub ignores in entity_adjudication.py / map_fields.py /
destination_profiles.py; (b) two late `# noqa: E402` imports in
map_fields_node.py that break a layering cycle; (c) two `return wrapper`
`type: ignore[return-value]` lines in src/utils/retry.py (functools.wraps
signature, invisible to mypy — arrived via the retry layer move); (d) one
test-double assignment in test_cardinality_classifier.py. No new suppressions
were introduced; these annotate lines the wave (or its file moves) added.
