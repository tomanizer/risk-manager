# WI-5.1.6

## Status

**DONE** - Merged to `main` on 2026-12-27 as MERGE_SHA_232: the v2 types, run identity and routing rules, with their tests in [PR #232](https://github.com/tomanizer/risk-manager/pull/232). Before the merge, an independent agent review passed and CI passed. The agent review is model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time.

**IN PROGRESS** - Slice A of the v2 daily run: contracts, run identity and routing policy. The repository owner approved the three-part split on 2026-12-27 and PM assigned the IDs.

| Slice | Work item | Outcome |
| --- | --- | --- |
| A | WI-5.1.6 (this item) | Frozen v2 types, run identity and pure routing rules |
| B | WI-5.1.7 | `start_daily_run_v2` for live inputs |
| C | WI-5.1.8 | Saved results, replay and public export |

The order is A, B, C. Each slice is one PR and starts after the previous one merges. Nothing in v2 is exported from the package before slice C.

- None. Every contract in the PRD's "Dependencies and sequencing" table was checked against the code on `main` at df99832. See "Verified upstream contracts".

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md`

Governing sections: "Result contract", "Routing and trust gate" (the rules, not the calls), including "Follow-up action" and "Completion", and "Run identity". From "Entry point and request", only the `RiskUnit` type and the `supersedes_run_id` model field under "Correction links".

The PRD assigns each section, acceptance criterion and test-intent bullet to one slice. "PRD allocation" below repeats those owners and adds the rechecks.

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: none in this slice. It emits no event. WI-5.1.7 adds the `daily_run_v2` event and WI-5.1.8 updates the adoption matrix note.

## Purpose

Define the v2 result types, the run ID and one set of routing rules, so that the live run and the saved-result checks share them. A target result cannot be built if its outcome, routing or walker results contradict the evidence it carries. "Out of scope" lists the checks that need the whole run.

## Scope

New module replay_v2.py:

- `RiskUnit`, `PackPin`, `ReplayManifest` and the orchestrator version `2.0.0`
- canonical JSON, the pack digest, `pin_inputs` and `derive_run_id`, per "Run identity"
- walker versions taken by `pin_inputs` from the exported `QUANT_WALKER_VERSION` and `WALKER_VERSION`
- a `ReplayManifest` type that accepts any nonblank walker version. It does not compare one with the current constants.

New module policy_v2.py:

- the closed enums `TargetOutcome`, `RiskQuality`, `DriverStatus` and `NextAction`
- pure functions for risk quality, walker eligibility, final handoff, driver status, follow-up action, terminal status, `partial`, `degraded` and `generated_at`. `partial` takes the target outcomes and is applied to a run by WI-5.1.7 and WI-5.1.8. These are the only implementation of each rule.

New module contracts_v2.py:

- every field of `TargetResultV2` and `DailyRunResultV2`, frozen, with unknown fields rejected
- strict types for `assessed_count`, `partial` and `degraded`
- `supersedes_run_id` as null or a complete run ID (candidate difference 1, model field)
- `TargetResultV2.validate_evidence`, which checks one target against its own evidence: outcome, required evidence, control handoff, walker eligibility, equal nested profiles, `validate_for_handoff()`, final handoff, driver status and action

Reuse v1's `ReadinessState`, `HandoffStatus`, `TerminalRunStatus`, `TargetHandoffEntry` and control gate by importing them. Do not copy or change them.

## Out of scope

- `start_daily_run_v2`, any retrieval or walker entry-point call, request checks and telemetry (WI-5.1.7)
- Run-level checks on `DailyRunResultV2`, the check for recorded profile fields, repeated scopes and saved-result reload (WI-5.1.8)
- Deriving a target's recorded quality again from its profile, history and dates. That needs `profile_dates`, which only the run holds (WI-5.1.8).
- Checking that a target's evidence has the requested scope, measure, date and snapshot, and the pack and walker versions in the manifest. `TargetResultV2` does not check these. The request and manifest are held by the run (WI-5.1.8).
- Fixing the stored orchestrator version at `2.0.0` on reload, candidate difference 2 (WI-5.1.8)
- Any change to the package `__init__.py` or its exports
- Any change to v1 results, run IDs, operation names, gate precedence or events
- `validated_daily_json()` and all attribution code
- New calculations, trust rules or walker classifications

Until WI-5.1.8 merges, `DailyRunResultV2` does not reject run-level contradictions, and neither v2 result type checks the scope, measure, date, snapshot or versions of target evidence. WI-5.1.7 checks the live service results as it retrieves them. Say so in both docstrings.

## Dependencies

All are merged to `main`:

- WI-5.1.4-replay-determinism-tests
- WI-5.1.5-daily-var-fixtures
- WI-1.1.12-risk-observation-validation
- WI-1.1.13-profile-calendar-window
- WI-2.1.7-control-input-validation
- WI-4.2.7-quant-walker-v2-replay-determinism-tests
- WI-4.3.4-time-series-walker-telemetry-adoption

The last two carry the earlier Quant and Time Series items in their sequences.

## Verified upstream contracts

Checked at df99832 by reading the code, running the existing suites and calling the public functions on the ten synthetic cases, a 30-date calendar, a constant series and zero or missing priors.

| Contract | Code on `main` | Meets the PRD's need |
| --- | --- | --- |
| Validated risk observations and index construction | `FixtureRow`, `FixtureSnapshot`, `RiskSummaryFixturePack` and `FixtureIndex` in `src/modules/risk_analytics/fixtures/loader.py` | Yes for this slice. An invalid pack is always rejected, but two faults raise `TypeError` where the contract requires `ValueError`. WI-1.1.14 fixes that before WI-5.1.7. |
| Validated control input | `ControlsIntegrityFixturePack` and `ControlsIntegrityFixtureIndex` in `src/modules/controls_integrity/fixtures/loader.py` | Yes |
| `validate_assessment`, with and without an index | `src/modules/controls_integrity/service.py` | Yes |
| `PROFILE_WINDOW_DAYS`, `get_profile_dates`, `validate_profile_history`, `validate_saved_profile_history`, `validate_saved_profile_sources` | `src/modules/risk_analytics/service.py`, exported from the package | Yes |
| `summarize_change`, `QUANT_WALKER_VERSION` | `src/walkers/quant/walker.py` | Yes |
| `QuantInterpretation.validate_for_handoff()` | `src/walkers/quant/contracts.py` | Yes |
| `assess_time_series`, `WALKER_VERSION` | `src/walkers/time_series/walker.py` | Yes |
| `TimeSeriesAssessment.validate_for_handoff()` | `src/walkers/time_series/contracts.py` | Yes |

## Target area

Files in plain text do not exist yet.

- `src/orchestrators/daily_risk_investigation/`: new files contracts_v2.py, policy_v2.py and replay_v2.py
- `tests/unit/orchestrators/daily_risk_investigation/`: new files test_contracts_v2.py, test_policy_v2.py and test_replay_v2.py

## Candidate implementation

Reference only: branch codex/daily-var-attribution at 3dc2e89. Unmerged candidate code is not an accepted contract.

The commits touch several layers, so they cannot be cherry-picked whole. Take the final file content at 3dc2e89, keep only the parts in scope and record the source commits in the PR.

| Commit | Part to draw on |
| --- | --- |
| e01dbc2 | First version of the result fields and run identity |
| 8d9a2e3 | `policy_v2` rules and target evidence checks |
| bd88a8d | Walker handoff checks in `validate_evidence` |
| f0c3563 | Strict field types. Leave its attribution edits. |
| 3dc2e89 | Nonblank version rule in `replay_v2` |

Changes needed:

1. **Difference 1, model field.** The candidate accepts any nonblank `supersedes_run_id`. Accept only null or `drun_` followed by exactly 64 lowercase hex digits, matching the whole string.
2. **Leave out later-slice code.** Omit `require_recorded_profile_fields`, `_scope_evidence`, `validate_scope`, `_validate_readiness` and `_validate_completion`. They belong to WI-5.1.8.
3. **Leave out `validated_daily_json()`.** It is in the candidate's `contracts_v2`.
4. **Add two rule functions.** The candidate works out `driver_status` and `partial` inline, in more than one place. Move each into `policy_v2`.
5. **Write new unit tests.** The candidate tests most of these rules only through the live run.

## PRD allocation

Each requirement has one owner. A recheck does not move ownership.

| Bullet for the v2 run in the PRD's "Acceptance criteria" | Owner | Rechecked in |
| --- | --- | --- |
| Every synthetic case returns its expected v2 result | WI-5.1.7 | WI-5.1.8, on reload |
| Every requested target is accounted for in order, and no run without an assessed target completes cleanly | WI-5.1.7 | WI-5.1.8, on reload |
| Neither walker is called on a control hold, a degraded current value, or a missing or degraded comparison | WI-5.1.7 | This item, for the eligibility rule |
| Contradictory control, risk or walker evidence raises `ValueError` before it can affect a returned result | WI-5.1.7 | This item for one target, WI-5.1.8 for a whole run |
| No result names a cause, and a held target never receives `REQUEST_ATTRIBUTION` | WI-5.1.6 | WI-5.1.7, on live results |
| A reused snapshot ID with changed content, versions or calendar gives a new run ID | WI-5.1.6 | WI-5.1.8, through the public entry point |
| Saved results reload without retrieval, with a rejection test for every rule | WI-5.1.8 | None |
| v1 results, run IDs and events are unchanged | WI-5.1.8 | Every slice keeps the v1 suites passing |

| Bullet in the PRD's "Test intent for the v2 run" | Owner | Rechecked in |
| --- | --- | --- |
| Short calendar | WI-5.1.7 | None |
| Constant series | WI-5.1.7 | None |
| Prior values | WI-5.1.7 | This item, for the quality rule |
| Controls | WI-5.1.7 | None |
| Walker errors | WI-5.1.7 | None |
| Correction links | WI-5.1.7 | This item for the model field, WI-5.1.8 on reload |
| Altered live profile | WI-5.1.7 | None |
| Altered saved results | WI-5.1.8 | None |

Requirements outside those two lists: the result fields, routing rules and "Run identity" functions belong here. Request checks, call order and "Telemetry" belong to WI-5.1.7. "Saved results", byte-identical results in a new process, the public exports and the adoption matrix note belong to WI-5.1.8.

## Acceptance criteria

- The fields of `TargetResultV2` and `DailyRunResultV2` match the PRD tables exactly. All v2 models are frozen and reject unknown fields.
- The four enums contain exactly the PRD values. No field or enum value names or implies a cause.
- Each routing function gives the PRD result for every row of its table, with the first matching row deciding.
- `HISTORY_LIMITED` applies when either volatility classification is `INSUFFICIENT_HISTORY`. That condition is left out when a `RiskSummary` is supplied, because a summary does not carry the classifications.
- No combination of quality, walker result or failure changes a control hold to a releasing status or gives a held target `REQUEST_ATTRIBUTION`.
- Building a `TargetResultV2` that contradicts its own evidence raises `ValueError`, for each rule listed in "Test intent".
- `supersedes_run_id` accepts null and a complete run ID, and rejects everything else, including a run ID followed by a newline.
- `derive_run_id` hashes exactly the keys in "Run identity". `pin_inputs` covers the complete packs and always records both walker versions and orchestrator version `2.0.0`.
- Changing the content, `data_version`, `service_version` or calendar of either pack, or any manifest version, gives a different run ID under the same snapshot ID.
- The new modules make no retrieval call and no walker entry-point call, read no file or clock and emit no event. `validate_assessment` and `validate_for_handoff()` are allowed.
- `ReplayManifest` accepts any nonblank walker version, including one that differs from the current constant.
- `__all__` in `src/orchestrators/daily_risk_investigation/__init__.py` is unchanged, and the existing v1 source and tests are unchanged and pass.

## Test intent

Unit tests only. Tests may build evidence with the merged services, walkers and `scripts/daily_var_fixtures.py`. The new modules may not retrieve data, call a walker entry point or import the fixture script. They may call `validate_assessment` and `validate_for_handoff()`.

test_policy_v2.py:

- `test_risk_quality_first_matching_row`: every quality row, including no prior date, a missing prior alongside another gap, a degraded prior, fewer than 60 dates, and a present zero prior
- `test_volatility_classification_limits_only_a_profile`: each classification alone as `INSUFFICIENT_HISTORY`, and the same facts supplied as a summary
- `test_walker_eligibility_matrix`: every control handoff status with every quality
- `test_final_handoff_first_matching_row`: includes a caveat from each walker alone
- `test_follow_up_action_first_matching_row`: includes `HIGH`, `MODERATE` and `LOW` significance, and a trust hold combined with a service failure
- `test_held_target_never_requests_attribution`: every hold with every quality and significance
- `test_terminal_status_first_matching_row`: includes all excluded, and failed with no target assessed
- `test_driver_status_needs_both_interpretations`: both, each alone and neither
- `test_partial_needs_some_but_not_all_assessed`: none, some and all assessed, with failed, excluded and skipped targets
- `test_degraded_flag_ignores_unselected_targets`
- `test_generated_at_uses_latest_assessment_or_fixed_time`
- `test_v2_enums_are_closed`

test_contracts_v2.py:

- `test_result_fields_match_the_prd`
- `test_models_are_frozen_and_reject_unknown_fields`
- `test_counts_and_flags_are_strict`: a Boolean or float count and an integer flag
- `test_supersedes_run_id_field`: null, a v1 run ID, a v2 run ID, blank text, `degraded-prior`, `drun_xyz`, uppercase hex and a trailing newline
- `test_target_accepts_consistent_evidence`: one target for each outcome
- `test_target_rejects_contradictory_evidence`, one case for each rule:
  - a walker result together with that walker's error
  - an outcome that does not match the errors
  - missing required evidence, and evidence on an unselected target
  - an altered control handoff, and an altered assessment
  - walker evidence on a control hold or an ineligible quality, and a missing walker outcome on an eligible target
  - a walker profile that differs from the target profile
  - an interpretation that fails `validate_for_handoff()`, for each walker
  - a wrong final handoff, driver status and action

test_replay_v2.py:

- `test_digest_matches_the_pinned_fixture_digests`: the nine digests in the PRD
- `test_canonical_json_rejects_non_finite_numbers_and_keeps_non_ascii`
- `test_manifest_records_versions_from_the_walker_exports`
- `test_manifest_rejects_blank_versions_and_bad_digests`
- `test_manifest_accepts_another_nonblank_walker_version`
- `test_run_id_matches_an_independent_calculation`: built in the test from primitive JSON
- `test_run_id_changes_with_each_request_field`: includes target order, repeats, display name, unit and correction link
- `test_run_id_changes_with_pack_content_versions_and_calendar`

## Evidence and replay expectations

- Upstream assessments, profiles, histories, interpretations and errors are carried unchanged. The types add no summary of them.
- A digest covers the whole pack, including dates and rows that the run does not read.
- Elapsed time, file paths and wall-clock time never enter the run ID.

## Stop conditions

- A rule needs a private copy of an upstream check, or a change to a module, a walker or shared infrastructure.
- A v1 symbol must change rather than be imported.
- The PRD table and the merged type for a field disagree. Return the conflict to the PRD author.
- The slice appears to need retrieval, telemetry, a package export, `validated_daily_json()` or attribution code.

## Review focus

- Row order in each routing table
- One set of rules, usable by both the live run and the saved-result checks
- No later-slice code or public export carried in from the candidate
- Each rejection test fails for the rule it names

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-5.1-v2 is on `main` (PR #221).
2. **Scope clarity** - Met. Three new modules and their unit tests, about 380 source lines.
3. **Dependency clarity** - Met. Every upstream contract is on `main` and was checked against the code.
4. **Target location** - Met.
5. **Acceptance clarity** - Met. Each criterion is pass or fail.
6. **Test clarity** - Met. Unit tests are named, with degraded and edge cases.
7. **Evidence / replay** - Met.
8. **Decision closure** - Met. The split and IDs are approved. No ADR is missing.
9. **Shared infra** - Met. Canon is linked and this slice has no impact.
