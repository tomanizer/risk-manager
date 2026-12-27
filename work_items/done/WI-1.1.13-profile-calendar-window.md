# WI-1.1.13

## Status

**DONE** - Merged to `main` on 2026-12-27: the specification in [PR #214](https://github.com/tomanizer/risk-manager/pull/214) and the implementation in [PR #215](https://github.com/tomanizer/risk-manager/pull/215). WI-1.1.12 merged first, in PR #213. The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** on a stack. On 2026-12-25 the repository owner explicitly approved building this item on its reviewed, unmerged specs. The branch also carries the reviewed, unmerged WI-1.1.12 code at `fceee14`. Merge order is unchanged: WI-1.1.12 and spec `1a60379` first, then this code.

### Blockers before this item was started

| Blocker | Cleared when | Owner |
| --- | --- | --- |
| The contract, spec commit `1a60379`, is not approved | A human merges it, or a human explicitly approves stacking this work on it | Human |
| WI-1.1.12 is not merged. This item needs its spec commit `917dccc` and its implementation, last seen at `fceee14` on `coding/wi-1.1.12-risk-observation-validation` | A human merges both, or a human explicitly approves stacking this work on them | Human |

A PM or agent review does not clear either blocker. If the contract or WI-1.1.12 changes before then, PM rechecks this item against the new version first.

Most of the code already exists as unmerged commits (see `Existing implementation`). This is a bounded reuse, gap-fill and review task. Phase 1 otherwise remains closed.

## Linked PRD

`docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`, in particular:

- `Profile window and history validation` (all subsections)
- `Delta field semantics (normative)`, `Volatility policy` and `Status model`
- `Numeric fixture rows` (delivered by WI-1.1.12)
- the profile entries under acceptance criteria and test cases

The PRD decides if this item and the PRD differ.

## Linked ADRs

- ADR-001 (typed schemas are the source of truth)
- ADR-002 (pinned replay identifiers)
- ADR-003 (evidence model; no module-local evidence fields)
- ADR-004 (one shared, pinned calendar path)

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: none. The new functions emit no event. No shared component, payload or matrix entry changes, and no migration is needed.

## Purpose

Give consumers the dates of the default profile window, and one governed way to confirm that a summary or profile and its dated history describe the same observations, both live and after reload.

## Scope

Add five public names to `src.modules.risk_analytics`, with the PRD signatures:

- `PROFILE_WINDOW_DAYS`
- `get_profile_dates`
- `validate_profile_history`
- `validate_saved_profile_history`
- `validate_saved_profile_sources`

Extract private pure helpers from the existing operations where the live check needs the same calculation. Add unit tests for every rule.

## Out of scope

- WI-1.1.12 rules: fixture loader, fixture schema, output models and `_sample_std`
- Any change to results, statuses, reasons, thresholds or events of the four existing operations
- `service_version`, fixture data, replay expectations and PRD text
- Consumer fixtures (`scripts/daily_var_fixtures.py`, WI-5.1.5), attribution, walkers, orchestrators and UI <!-- drift-ignore -->
- Persistence, a saved file format or raw JSON checks
- Rules for the cases listed under `Known limits`

## Dependencies

Complete, in `work_items/done/`:

- WI-1.1.6-risk-summary-business-day-resolver
- WI-1.1.7-risk-change-profile-and-replay
- WI-1.1.11-risk-service-structured-logging

Merged first:

- WI-1.1.12-risk-observation-validation (PR #212 and PR #213)
- The PRD-1.1-v2 change in `1a60379` (PR #214)

## Target area

These five files are the complete write area for the implementation:

| Path | Permitted change |
| --- | --- |
| `src/modules/risk_analytics/service.py` | The constant, four functions, their private helpers, and behaviour-preserving extraction from existing operations |
| `src/modules/risk_analytics/__init__.py` | Export the five names only |
| `tests/unit/modules/risk_analytics/test_change_profile_service.py` | One import and new window tests; existing tests unchanged |
| `tests/unit/modules/risk_analytics/test_point_quality.py` (from WI-1.1.12) | Imports, new live-check tests, and the live-check block at the end of `test_status_is_consistent_from_intake_to_profile`; no existing assertion changed | <!-- drift-ignore -->
| `tests/unit/modules/risk_analytics/test_saved_profile_history.py` (new) | Saved-check and source-check tests with a local pack builder | <!-- drift-ignore -->

The only other permitted change is the governed move of this file between `work_items/` folders.

## Existing implementation

Reuse these commits from the local branch `codex/daily-var-attribution`, in this order. Take only the listed files:

| Commit | Take | Applying on `fceee14` |
| --- | --- | --- |
| `335a9e1` | `service.py`, `__init__.py`, `test_change_profile_service.py` | Clean |
| `ebdfb2b` | The same three files | Clean |
| `b86f0cc` | `service.py`, `__init__.py`, `test_point_quality.py` | Source clean. The test import hunk conflicts: keep the WI-1.1.12 imports, then add `patch` and `validate_profile_history` |
| `c1cffb1` | `service.py`, `__init__.py`, `test_saved_profile_history.py` | Clean |
| `b2aa70e` | The same three files | Clean |
| `88c6814` | `service.py` and `test_saved_profile_history.py` only; leave out its PRD and work-item edits | Clean |

This was checked by applying the `src` and `tests` changes in order to an export of `fceee14`. The resulting `service.py` equals the one on the candidate tip, `3dc2e89`.

Take nothing from:

- `a00465b`, which changes only PRDs and work items across several items; the approved PRD text replaces it
- `bd88a8d`, which changes only WI-5.1.6 orchestrator source and tests
- the tip version of `__init__.py`, which also exports attribution names

### Gaps to close

The candidate accepts or does the following, contrary to the PRD:

1. **Live classifications.** `validate_profile_history` accepts a changed `volatility_regime` or `volatility_change_flag`.
2. **Non-finite numbers.** `validate_saved_profile_history` accepts unchecked copies with:
   - NaN or positive infinity in `rolling_std`
   - NaN in an interior history point, whether `OK` or `DEGRADED`
   - infinite deltas that agree with an overflowing difference between two finite observations
3. **Source versions.** `validate_saved_profile_sources` accepts different `data_version` or `service_version` values.
4. **Outdated test.** `test_shared_sources_require_consistent_dates_and_ids_even_with_different_gaps` accepts pairs with different data versions. Give its packs one shared version, so that each rejection comes from the snapshot conflict and not from the version.
5. **Borrowed fixtures.** `test_saved_profile_history.py` imports `scripts.daily_var_fixtures`, so it cannot be collected on this base. Build the packs inside the test file. <!-- drift-ignore -->
6. **Missing tests.** These are marked **(add)** under `Test intent`.

For gap 1, use the existing classification helpers and window rules. Do not copy the bands, and do not call a public retrieval operation, because that would emit an event.

## Acceptance criteria

Every rejection raises `ValueError` or a subclass. None returns a `ServiceError`, a status or a degraded result. Success returns `None`, and the evidence is never changed.

### Public surface and window

1. **Exports.** The five names have the PRD signatures and are exported from `src.modules.risk_analytics`. No attribution name is exported, and existing exports remain.
2. **Constant.** `PROFILE_WINDOW_DAYS` is 60 and is the single source for `get_profile_dates` and the default window of `get_risk_change_profile`.
3. **Window dates.** `get_profile_dates` returns up to 60 ascending calendar dates ending on `as_of_date`.
   - A shorter calendar prefix is returned in full, down to one date on the first calendar date.
   - Dates with a missing snapshot, a missing row or a degraded observation are kept, including an anchor whose snapshot is missing.
   - An anchor outside the calendar raises `BusinessDayResolutionError`.

### Common rules

4. **Input types.** Both history checks accept a `RiskSummary` and a `RiskChangeProfile`.
5. **Exact comparison.** Numbers are compared exactly, with no tolerance. Positive and negative zero are equal, and null equals only null.
6. **Default request only.** Both history checks reject a result that differs because of an explicit comparison date or `require_complete=True`.
7. **Isolation.** None of the four functions calls a public retrieval operation or emits an event. The two saved checks use no fixture index, file or default pack.
8. **Valid evidence passes.** Both history checks accept every default summary or profile that the service returns with its matching history, directly and after a JSON round trip.

### Live check

9. **Pinned target.** The summary's `snapshot_id` exists in the index, belongs to `as_of_date` and has a row for the scope and measure.
10. **Summary.** Every `RiskSummary` field equals the service result for the default request. For a `RiskChangeProfile`, both volatility fields also match.
11. **History.** Every history field equals the service result for the window. An omitted, invented, repeated, reordered or relabelled point is rejected. A genuine gap is accepted.

### Saved check

12. **Window and identity.**
    - `profile_dates` is nonempty, strictly increasing, at most 60 dates long and ends on `as_of_date`.
    - The history bounds are its first and last dates.
    - Summary, history and points share one measure and one full `NodeRef`, including `node_name`.
    - Summary and history share one `service_version`.
    - `generated_at` is 18:00 UTC on `as_of_date`.
13. **Finite numbers.** Every populated number in the summary and history is finite, even in unchecked copies.
14. **Points.** Points are an ordered subset of `profile_dates` with unique dates, unique snapshot IDs and status `OK` or `DEGRADED`.
15. **Current and prior.**
    - The anchor point exists and matches `current_value` and `snapshot_id`.
    - `compare_to_date` is the previous window date, or null in a one-date window.
    - `previous_value` equals the point on that date, including a degraded one, and is null when there is none.
16. **Deltas and count.** Both deltas equal the exact unrounded results, including nulls. `history_points_used` equals the number of `OK` points.
17. **Rolling fields.** Using `OK` points only:
    - with none, all four fields are null
    - otherwise the minimum and maximum equal the observed extremes, and the mean lies between them
    - `rolling_std` is null below two points, then populated and nonnegative
    - `rolling_std` is zero for equal values and positive for different ones, except that zero is accepted when the range is at most five times `5e-324`
18. **Volatility availability.** For a profile, each volatility field is `INSUFFICIENT_HISTORY` exactly when its minimum-history rule fails. The short window is the last ten window dates, and gaps use up dates.
19. **Status.** Both statuses follow the PRD precedence table.
20. **Reasons.** Both reason tuples match the PRD codes, dates and order exactly. A missing comparison observation needs exactly one of the three accepted explanations.

### Source check

21. **Versions.** All summaries share one `data_version` and one `service_version`.
22. **Snapshot identity.** Each observed date has one snapshot ID, and each snapshot ID has one date.
23. **Snapshot existence.** A date reported as `COMPARE_SNAPSHOT_NOT_FOUND` has no point in any history and is not reported as `COMPARE_NODE_MEASURE_NOT_FOUND`.
24. **Snapshot quality.** Contradictions are rejected using only the inferences in the PRD table. A degraded point alone proves nothing about its snapshot.
25. **Accepted evidence.** An empty tuple, a single pair, repeated identical pairs and scopes with different gaps pass. Pair order does not affect the result.

### Regression and boundary

26. **No regression.** Existing unit and replay tests pass with their assertions unchanged. Results, statuses, reasons, events, fixtures and `service_version` are unchanged.
27. **Boundary.** The diff over the approved base stays inside `Target area`. Tests import nothing from `scripts/`.

## Test intent

All new tests are unit tests. Tests marked **(add)** are not in the candidate. Each rejection test changes one fact, so that it fails for the rule it names.

| Criterion | Tests |
| --- | --- |
| 1 | **(add)** Import the five names from the package; check that they are in `__all__` and that no attribution name is. |
| 2-3 | A 65-date calendar with a missing snapshot, a four-date prefix, one date and an anchor outside the calendar. Repeated calls match. **(add)** Exactly 60 dates, a missing row, a degraded date and an anchor with no snapshot. |
| 4, 8 | Clean, degraded and missing cases. **(add)** Both input types through both history checks, directly and after a JSON round trip, on short and full windows. |
| 5 | Deltas changed within the standalone model tolerance. **(add)** Negative zero in place of zero is accepted. |
| 6 | **(add)** An explicit different comparison date, and `require_complete=True` with a gap, through both history checks. |
| 7 | No event from either history check, and no index lookup or deviation calculation in the saved check. **(add)** No event from `get_profile_dates` or the source check. |
| 9-10 | Wrong snapshot, service version, count, comparison date and mean. **(add)** A real snapshot from another date, a scope without a row, an unsupported measure, each remaining summary field, and each volatility field changed to another valid value. |
| 11 | Omitted, repeated, relabelled and altered points, with and without a genuine gap. **(add)** Reordered and invented points, and changed bounds, scope, status, reasons and version. |
| 12 | A window with a date removed. **(add)** Empty, unordered, repeated, overlong and wrongly anchored `profile_dates`; mismatched bounds, scope, measure, `node_name`, version and `generated_at`. |
| 13 | **(add)** NaN and both infinities in each summary number and in first, interior, prior and current points; NaN in a degraded interior point; an infinite delta from two finite observations. |
| 14-16 | Delta changes. **(add)** Repeated, unordered and out-of-window points, a repeated snapshot ID, a missing anchor point, and mismatched current value, snapshot ID, comparison date, prior value and count. A degraded prior value is kept. |
| 17 | Each rolling field with zero, one and two `OK` points; altered extremes, mean and deviation; ranges of five and six times `5e-324`. **(add)** A nonzero deviation for constant values. |
| 18 | Four valid short-window points because of gaps. **(add)** The boundaries of 19 and 20 baseline points and five short-window points. |
| 19-20 | Combined degraded and missing dates, first calendar date, all three missing-comparison causes, and missing, extra, reordered, misdated and conflicting reasons. **(add)** A wrong status on each object with correct reasons. |
| 21 | **(add)** Different `data_version` and different `service_version`, each in both pair orders. For `service_version`, change the summary and its history together. |
| 22 | Conflicting ID for one date, and one ID on two dates, using one shared version. **(add)** Both pair orders. |
| 23-24 | Existence and quality conflicts in both pair orders; a row-only defect beside a clean point. |
| 25 | Empty tuple and different scoped gaps. **(add)** A single pair and repeated identical pairs. |
| 26 | Existing unit, telemetry and replay tests. |

## Known limits

The PRD does not require rejection of these cases. Do not add a rule or a test that presents them as errors. Mention them in the PR.

- **Different windows.** Two pairs with one anchor but different window lengths can each pass the saved check, and then pass the source check together. The source check does not receive `profile_dates`. A caller that needs one window must pass the same `profile_dates` when it checks each pair.
- **Unchecked copies.** The saved check does not recheck everything that model validation covers. An unchecked copy with an altered mirror field (`node_level`, `hierarchy_scope`, `legal_entity_id`) or a blank version can pass if the rest agrees. Loading saved JSON through the typed models rejects both.
- Everything under `What these checks do not prove` in the PRD.

## Evidence and replay

- The typed outputs, their snapshot and version fields, and the caller's stored `profile_dates` are the evidence. No evidence or trace field is added.
- The live check compares with the supplied pinned index only. It never falls back to a default or latest pack.
- Repeated calls with the same index or arguments give the same result.
- `VOLATILITY_RULES_V1` and `service_version` do not change, and replay fixtures are not refreshed.
- A saved check shows consistency, not origin. Docstrings and the PR must not claim more.

## Verification

Run on the exact revision under review, and again after any fix. `<base>` is `origin/main` after the merges, or the human-approved stack base:

```sh
.venv/bin/python -m pytest -q tests/unit/modules/risk_analytics tests/replay/risk_analytics
.venv/bin/python scripts/ci/run_push_gate.py --python --skills
.venv/bin/python scripts/work_items_validate.py --ref HEAD
.venv/bin/python scripts/drift/run_all.py --fail-on-findings
git diff --check <base>..HEAD
git diff --stat <base>..HEAD
git grep -n "daily_var_fixtures" HEAD -- src/modules/risk_analytics tests/unit/modules/risk_analytics
```

The last command must find nothing. The PR must also show that the tests for gaps 1 to 3 fail against the unmodified candidate `service.py`.

## Stop conditions

Stop and return to PM if:

- a blocker is not cleared, or the approved PRD or WI-1.1.12 differs from the version used here
- a file outside `Target area` has to change
- an existing assertion, fixture, replay expectation, result, event or `service_version` has to change
- evidence returned by the service for a default request fails a check
- a rule needs a new tolerance, status, reason code or public name
- the PRD does not settle a behaviour the code or a test needs

## Review focus

- Each criterion against the PRD text, not against the candidate code
- Extraction from `get_risk_summary`, `get_risk_history` and `get_risk_change_profile` changes no result, status, reason or event
- The live check reuses the service's calculation and classification rules, with no second copy of the bands
- All six gaps closed, with rejection tests that fail for the intended reason
- Known limits stated and not turned into rules
- No attribution export, consumer fixture import or WI-5.1.6 code

## Suggested agent

Coding Agent, then an independent Review Agent. A human decides the merge.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. The `1a60379` change merged in PR #214, and PRD-1.1-v2 defines every rule used here.
2. **Scope clarity** - Met. One outcome: five public names and their tests, with exclusions listed.
3. **Dependency clarity** - Met. WI-1.1.12 and every other dependency are done.
4. **Target location clarity** - Met. Five named files in `src/modules/` and `tests/`.
5. **Acceptance clarity** - Met. Twenty-seven pass-or-fail criteria and an explicit review focus.
6. **Test clarity** - Met. Unit tests mapped to criteria, with degraded and edge cases; existing replay tests as the regression check.
7. **Evidence and replay clarity** - Met. No new evidence fields, version bump or fixture refresh.
8. **Decision closure** - Met. No new ADR is needed and no PRD question is left to the coder.
9. **Shared infrastructure dependency clarity** - Met. Canon linked; impact is none.
