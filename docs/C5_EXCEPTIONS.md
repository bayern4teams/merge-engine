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

## L7 follow-ups recorded here rather than silently dropped

- `tests/part1` (1809 of its 1817 tests) is not in `check.py test`:
  pre-existing failures predate P21 and migrating that tree is a separate
  task (comment in `scripts/check.py`). Strict mode (L7) applies to every
  pytest run, so part1 must also stay XPASS-free whenever it is run — its
  xfails are already `strict=True` at each marker.
- Python has no dependency lockfile (M2): `requirements.txt` is GENERATED
  from `pyproject.toml` with `>=` ranges; CI installs the same way. Decided
  2026-12-20: out of scope for this prompt; revisit with a pip-compile/uv
  lock decision. The frontend `package-lock.json` is committed.
