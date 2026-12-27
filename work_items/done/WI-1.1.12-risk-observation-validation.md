# WI-1.1.12

## Status

**DONE** - Merged to `main` on 2026-12-27: the specification in [PR #212](https://github.com/tomanizer/risk-manager/pull/212) and the implementation in [PR #213](https://github.com/tomanizer/risk-manager/pull/213). The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS, conditional on the PRD change.** The contract for this item is the `Numeric fixture rows` section of PRD-1.1-v2, added by spec commit `917dccc`. When this item was written, that commit still needed independent review and a human merge.

- Do not merge the implementation before the spec change is on `main`, or ahead of it in the same reviewed stack.
- If review changes the spec, recheck this item against the new text before assigning it.

The code already exists as unmerged commits (see `Existing implementation`). This is a bounded reuse, gap-fill and review task, not a new build. Phase 1 otherwise remains closed.

## Linked PRD

`docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`, in particular:

- `Numeric fixture rows` (all subsections)
- `Secondary output: RiskHistoryPoint`
- `Case: invalid source pack` and `Case: non-finite returned number`

## Linked ADRs

- ADR-001 (typed schemas are the source of truth)
- ADR-002 (pinned replay identifiers)
- ADR-003 (evidence model; no module-local evidence fields)
- ADR-004 (pinned calendar; unchanged here)

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`

Impact: none. No shared component, telemetry payload or adoption-matrix entry changes, and no migration is needed.

## Purpose

Reject impossible risk observations before they are indexed, and reject non-finite results before they are returned, so that a data defect can never look like a valid number or a missing value.

## Scope

- Strict fixture rows: finite numeric values, `OK` or `DEGRADED` only.
- Strict Boolean `is_degraded` on snapshots.
- Non-blank string replay identifiers on every surface the PRD lists.
- Full pack revalidation when a `FixtureIndex` is built.
- Finite returned numbers, including a `ValueError` when a sample standard deviation overflows.
- Unit tests for each rule.

## Out of scope

- WI-1.1.13 work: `PROFILE_WINDOW_DAYS`, `get_profile_dates`, every `validate_*profile*` function, and everything commit `b86f0cc` adds to `test_point_quality.py` (one new test, plus an import and a block inside `test_status_is_consistent_from_intake_to_profile`).
- Retrieval statuses, status precedence, volatility bands, window lengths and any other calculation rule.
- `fixtures/risk_analytics/risk_summary_fixture_pack.json`, existing tests and replay expectations, and `service_version`.
- Rejecting Booleans or numeric strings in numeric fields of `RiskSummary`, `RiskDelta` or `RiskChangeProfile`. The PRD requires only finiteness there.
- Telemetry, walkers, orchestrators, UI, PRD text and package exports.

## Dependencies

Complete, in `work_items/done/`:

- WI-1.1.2-risk-summary-fixtures
- WI-1.1.7-risk-change-profile-and-replay

Merged first:

- The PRD-1.1-v2 change in `917dccc` ([PR #212](https://github.com/tomanizer/risk-manager/pull/212))

## Target area

These six files are the complete write area for the implementation:

| Path | Permitted change |
| --- | --- |
| `src/modules/risk_analytics/fixtures/loader.py` | Strict rows, flags and identifiers; revalidation in `FixtureIndex` |
| `src/modules/risk_analytics/contracts/history.py` | Strict finite point value, point statuses, identifiers |
| `src/modules/risk_analytics/contracts/summary.py` | Finite fields, identifiers |
| `src/modules/risk_analytics/service.py` | `_sample_std` overflow handling and its three call sites only |
| `fixtures/risk_analytics/risk_summary_fixture_pack.schema.json` | Row status list and identifier patterns |
| `tests/unit/modules/risk_analytics/test_point_quality.py` (new) | Tests for this item | <!-- drift-ignore -->

The only other permitted change is the governed move of this file between `work_items/` folders.

## Existing implementation

Reuse these commits from the local branch `codex/daily-var-attribution`, in this order:

`3935e4f`, `50859e0`, `e20477d`, `9b6dc3a`, `189f6b0`, `afb5ae2`

- Take only their changes to the six target files. Leave out their work-item and PRD edits. `189f6b0` conflicts on the old work-item file for this reason; keep this file instead.
- Do not copy `test_point_quality.py` from the branch tip, because that version includes WI-1.1.13 code.

The commits do not fully satisfy this item. The coder must also close these gaps:

1. **Byte-string identifiers (code and test).** The loader models, `RiskHistoryPoint` and `RiskHistorySeries` convert Python `bytes` identifiers to text. The PRD requires a string and rejects anything else.
2. **Missing tests** for behaviour the commits already have. These are marked **(add)** under `Test intent`.

## Acceptance criteria

Every rejection below raises `ValueError` (Pydantic's `ValidationError` qualifies). None returns a `ServiceError`, a `RequestValidationFailure`, a status or a degraded result.

1. **Row status.** The schema, the loader and `RiskHistoryPoint` accept only `OK` and `DEGRADED`. Each other `SummaryStatus` member is rejected by all three.
2. **Observation value.** The loader and `RiskHistoryPoint.value` accept finite integers and floats. Both reject NaN, both infinities, Booleans, strings (including numeric text), null and integers too large for a finite binary64 value. The schema rejects Booleans, strings and null; the loader is authoritative for finiteness and range.
3. **No repair.** One invalid row rejects the whole pack. An omitted row still follows the existing missing-data outcomes.
4. **Snapshot flag.** The schema and loader accept only a real Boolean for `is_degraded`, and reject numbers, strings and null.
5. **Replay identifiers.** Empty, whitespace-only and non-string values are rejected, never trimmed or defaulted, on each surface:
   - schema and loader: pack `service_version` and `data_version`, snapshot `snapshot_id`
   - `RiskHistoryPoint.snapshot_id` and `RiskHistorySeries.service_version`
   - `snapshot_id`, `data_version` and `service_version` on `RiskSummary`, `RiskDelta` and `RiskChangeProfile`
6. **Index construction.** Building a `FixtureIndex` from a typed pack with an unchecked invalid nested copy fails before any lookup. A successful index uses the revalidated pack.
7. **Returned numbers.** Every populated current, prior, delta, rolling and history value is finite. A non-finite one raises and never becomes null. This includes an overflowing `delta_abs`, and the `delta_pct` from a prior of `1e-308` to a current value of `120`.
8. **Standard deviation.** An overflowing sample standard deviation raises `ValueError` from `get_risk_summary` and `get_risk_change_profile`. `get_risk_change_profile` also raises when only the 10-day short-window deviation overflows.
9. **Classification ratios.** If only an intermediate volatility ratio overflows and all returned values are finite, the call succeeds and the existing bands apply.
10. **Zero prior.** `delta_abs` keeps its signed change and `delta_pct` is null.
11. **Degraded observations.** With a degraded row or snapshot in the current, comparison or history position:
    - the point stays in history as `DEGRADED`, even when the row itself says `OK` in a degraded snapshot
    - rolling and volatility statistics exclude it
    - affected outputs keep the existing degraded status and dated reasons
12. **No regression.** Existing unit and replay tests pass unmodified. The fixture pack JSON and `service_version` are unchanged.
13. **Boundary.** The diff stays inside `Target area` and contains no WI-1.1.13 code.

## Test intent

All new tests are unit tests in `test_point_quality.py`. Existing replay tests provide the regression check. Items marked **(add)** are not in the reused commits.

| Criterion | Tests |
| --- | --- |
| 1 | Parametrize over every other `SummaryStatus` member against the schema, loader and point model. |
| 2 | Parametrize the rejected values against the loader and point model, and the JSON-expressible ones against the schema. **(add)** Accept a finite integer and a finite float in both, asserting the resulting `RiskHistoryPoint.value`. **(add)** Reject an integer too large for binary64, such as `10**400`, in both. The schema accepts that integer, so do not assert a schema rejection. |
| 3 | A single bad row fails the pack. Existing missing-data tests cover omission. |
| 4 | Reject `0`, `1`, `"0"`, `"false"`, `"true"` and null in the schema and loader. |
| 5 | Whitespace-only identifiers in the schema, loader, `RiskSummary` and `RiskHistoryPoint`. **(add)** The same for `RiskHistorySeries.service_version` and all three fields on `RiskDelta` and `RiskChangeProfile`. **(add)** Reject a non-string identifier, including `bytes`, on each typed surface. |
| 6 | Unchecked `model_copy` with a bad flag, value or status fails at `build_index()`. **(add)** The same for a blank identifier and an oversized integer. **(add)** A valid integer changed in by `model_copy` is indexed as its validated float. |
| 7 | Overflowing difference and percentage through `get_risk_summary`, `get_risk_delta` and `get_risk_change_profile`. Direct construction with non-finite `current_value` and rolling fields. **(add)** Direct construction with non-finite `previous_value`, `delta_abs` and `delta_pct`. |
| 8 | Baseline overflow through both operations. **(add)** Short-window-only overflow: 60 dates holding fifty zeros, five values of `-float_info.max`, then five of `float_info.max`. The profile call raises; `get_risk_summary` succeeds on the same pack, which proves the baseline is finite. |
| 9 | **(add)** Ten pairs of `1e300` and `-1e300`, then two values of `1e-10`. The profile returns finite fields and `HIGH`. |
| 10 | Existing zero-prior delta test. |
| 11 | Clean, degraded-row and degraded-snapshot cases in all three positions, checked across history, summary, delta and profile. |

## Evidence and replay

- No evidence or trace field is added. The typed outputs and their existing version metadata remain the evidence surface.
- Dated degraded reasons must be unchanged, so a reader can still see which observation was excluded and why.
- Accepted inputs give identical outputs. `VOLATILITY_RULES_V1` and `service_version` do not change, and replay fixtures are not refreshed.
- Repeating a call against the same pinned snapshot returns an equal result.

## Verification

Run on the exact revision under review, and again after any fix:

```sh
.venv/bin/python -m pytest -q tests/unit/modules/risk_analytics tests/replay/risk_analytics
.venv/bin/python scripts/ci/run_push_gate.py --python --skills
.venv/bin/python scripts/work_items_validate.py --ref HEAD
git diff --check origin/main..HEAD
git diff --stat origin/main..HEAD
```

The PR must also show that the new rejection tests fail against the source on `main`.

## Stop conditions

Stop and return to PM if:

- the spec change is rejected, or review alters a rule this item relies on
- a file outside `Target area` has to change
- existing fixture data, an existing test or a replay expectation has to change
- a retrieval status, calculation rule or `service_version` has to change
- a target file needs WI-1.1.13 code to work
- the PRD does not settle a behaviour the code or a test needs

## Review focus

- Each criterion against the PRD text, not against the reused commits
- `service.py` limited to `_sample_std` and its call sites
- Both gaps in `Existing implementation` closed
- Errors raised, never converted to null, a status or a degraded result
- No WI-1.1.13 code and no fixture-data change

## Suggested agent

Coding Agent, then an independent Review Agent. A human decides the merge.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-1.1-v2 is linked and defines every rule; its `917dccc` change merged in PR #212.
2. **Scope clarity** - Met. One outcome, with WI-1.1.13 work excluded by name.
3. **Dependency clarity** - Met. Both work-item dependencies are done and the PRD change is merged.
4. **Target location clarity** - Met. Six named files in `src/modules/`, `fixtures/` and `tests/`.
5. **Acceptance clarity** - Met. Thirteen pass-or-fail criteria and an explicit review focus.
6. **Test clarity** - Met. Unit tests mapped to criteria, degraded and edge cases listed, existing replay tests as the regression check.
7. **Evidence and replay clarity** - Met. No new evidence fields, version bump or fixture refresh.
8. **Decision closure** - Met. No new ADR is needed and no PRD question is left to the coder.
9. **Shared infrastructure dependency clarity** - Met. Canon linked; impact is none.
