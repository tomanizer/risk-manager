# WI-5.1.8

## Status

**BLOCKED** - Slice C of the v2 daily run: saved results, replay and public export. The repository owner approved the split on 2026-12-27. This item starts after WI-5.1.7 merges and the repository owner answers the open question below.

## Blocker

| Blocker | Owner | What clears it |
| --- | --- | --- |
| The live v2 run is not on `main` | WI-5.1.7 | WI-5.1.7 merges |
| Must a saved run reload when its manifest names an older version of a walker that returned no result in that run? | Repository owner | The owner decides, and the PRD author adds the rule to "Saved results" |

The other upstream contracts are on `main`. WI-5.1.6 lists them under "Verified upstream contracts".

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md`

Governing sections: "Saved results", the new-process proof in "Run identity", the export sentence in "Entry point and request", the adoption matrix sentence in "Telemetry", and "Open questions". WI-5.1.6 owns the manifest and run ID, and WI-5.1.7 owns the event. This matches the PRD's own labels.

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: the `src/orchestrators/` note in the adoption matrix gains the `daily_run_v2` event from WI-5.1.7. Shared behaviour does not change and there is no migration.

## Purpose

Make a saved v2 result reload under the same rules as a live one, then make v2 public. Until this slice merges, `main` offers no public v2 result with weaker guarantees than the PRD.

## Scope

In the contracts_v2.py module from WI-5.1.6:

- check the recorded `delta_abs`, `delta_pct` and `history_points_used` in `profile` and both nested walker copies, before the risk model can fill in defaults
- check a whole run against rules 1 to 7 in "Saved results", using the WI-5.1.6 rule functions, including those for `driver_status` and `partial`, `validate_assessment` without an index, `validate_saved_profile_history` and `validate_saved_profile_sources`
- make `run_id` strict, as `supersedes_run_id` already is. The merged field accepts `bytes` and `bytearray` in Python input and converts them to text.
- accept only orchestrator version `2.0.0`, in both the result and the manifest (candidate difference 2)
- check that each target's evidence has the run's scope, measure, date and snapshot, and the pack and walker versions in the manifest. WI-5.1.6 leaves this open.
- require identical evidence, outcome and action for repeated targets, apart from display names

In the package:

- export `start_daily_run_v2`, `DailyRunResultV2`, `TargetResultV2`, `ReplayManifest`, `PackPin`, `RiskUnit`, `RiskQuality`, `TargetOutcome`, `DriverStatus` and `NextAction`
- keep every v1 export
- extend the `src/orchestrators/` note in `docs/shared_infra/adoption_matrix.md`

## Out of scope

- `validated_daily_json()`, attribution exports, attribution source and attribution text in the package docstring or adoption matrix (candidate difference 3)
- A storage format, file access, persistence or an export helper
- Retrieval, risk calculation or a walker entry-point call during validation
- A second copy of a WI-5.1.6, module or walker rule
- A tolerance on any saved number
- Any change to v1, a module, a walker or shared infrastructure
- Any claim that a saved result is authentic. Only a replay with the original packs shows that.

## Dependencies

- WI-5.1.7-daily-investigation-v2-live-run

## Target area

Files in plain text do not exist yet.

- `src/orchestrators/daily_risk_investigation/`: contracts_v2.py from WI-5.1.6
- `src/orchestrators/daily_risk_investigation/__init__.py`
- `tests/unit/orchestrators/daily_risk_investigation/`: new file test_daily_v2_replay.py
- `docs/shared_infra/adoption_matrix.md`

## Candidate implementation

Reference only: branch codex/daily-var-attribution at 3dc2e89. Record the source commits in the PR.

| Commit | Part to draw on |
| --- | --- |
| e01dbc2, 8d9a2e3 | Run-level checks and their tests |
| bd88a8d | Recorded-delta check |
| 314f00f, 715f15f | Repeated scopes and shared snapshot pins, without `validated_daily_json()` |
| f0c3563 | `history_points_used` check, without the attribution edits |
| 3dc2e89 | Saved-manifest test |

Changes needed:

1. **Difference 2.** A saved result with `orchestrator_version` 9.9.9 reloads in the candidate when its run ID is recomputed. Reject it.
2. **Difference 3.** Remove `validated_daily_json()`, its tests and every attribution export and note.
3. **Error text.** One candidate test expects "contradicts its profile". The merged walkers say "does not follow from its profile". Change the test.
4. **Test isolation.** Changing a request or manifest field also breaks the run ID. Recompute the ID in the test so that the named rule is what fails. The candidate's main rejection test checks only that some error is raised.
5. **Inline rules.** The candidate works out `partial` in the run check and `driver_status` in the target check. Call the WI-5.1.6 functions instead.
6. **Missing cases.** The candidate has no rejection test for an altered `outcome`, `driver_status` or walker eligibility, a Boolean `history_points_used`, more than 60 profile dates, a pack version that differs from the manifest, or a walker version that differs from the manifest.

## Acceptance criteria

Owned PRD criteria:

- Every result returned for the ten synthetic cases reloads from its JSON as an equal object. No fixture, index, service retrieval or walker entry point is used.
- Every rule in "Saved results" has a rejection test that fails for that rule.
- v1 results, run IDs and events are unchanged. The existing v1 source and tests are unchanged and pass.

Further criteria:

- Building a result and reloading it apply the same rules. Every contradiction raises `ValueError`.
- A missing delta key, a delta that is null when it should be populated, and a `history_points_used` that is a Boolean, string or float are each rejected in all three profile copies.
- A result or manifest with any orchestrator version other than `2.0.0` is rejected, even with a recomputed run ID.
- A saved run whose manifest names an older version of a walker that returned no result follows the rule added after the owner's decision.
- `run_id` accepts only a string that is a complete run ID. Bytes are rejected, as for `supersedes_run_id`.
- A run needs at least one candidate target and has at most 60 profile dates.
- An invalid `supersedes_run_id` is rejected on reload, even with a recomputed run ID.
- Repeated targets that differ only in display name are accepted. Any other difference is rejected.
- Equal inputs give byte-identical result JSON in the same process and in a new one.
- Through the public entry point, changed pack content, versions or calendar under one snapshot ID gives a new run ID.
- The package exports the ten v2 names in "Scope" and every existing v1 name, and nothing else. The package contains no `validated_daily_json` and no attribution code.
- The adoption matrix note names the v2 event and WI-5.1.7, and does not mention attribution.

## Test intent

Unit and replay tests in test_daily_v2_replay.py. Rejection tests patch the retrieval functions and walker entry points to fail if called, and match the error of the rule they name.

Acceptance and replay:

- `test_synthetic_cases_reload_equal_without_retrieval`: all ten cases
- `test_replay_in_a_new_process_is_byte_identical`
- `test_reused_snapshot_id_gives_a_new_run_id`: risk values, control evidence, calendar and versions
- `test_correction_does_not_change_the_earlier_result`

Rejection:

- `test_saved_deltas_must_be_recorded`: each delta missing or null, in each of the three copies, plus the accepted null forms for a missing and a zero prior
- `test_saved_history_count_must_be_an_integer`: Boolean, string and float, in each copy
- `test_run_id_field_is_strict`: `bytes` and `bytearray` holding a complete run ID are rejected in both run ID fields
- `test_candidate_targets_minimum`: an empty tuple is rejected by the field limit, and one target is accepted
- `test_profile_dates_maximum`: 60 dates are accepted, and 61 are rejected by the field limit
- `test_rule_1_run_id`
- `test_rule_2_profile_dates`: empty on a ready run, populated on a blocked run, unordered, repeated and a wrong last date
- `test_rule_3_targets_and_pins`: missing, extra and reordered targets; wrong scope, measure, date, snapshot, pack version and walker version
- `test_rule_4_control_assessment`
- `test_rule_5_profile_history_and_sources`
- `test_rule_6_walker_evidence`: unequal nested profile, and a failed handoff check for each walker
- `test_rule_7_derived_fields`: one case each for `readiness_state`, `readiness_reason_codes`, `outcome`, control handoff, quality, walker eligibility, final handoff, driver status, action, `assessed_count`, `partial`, `degraded`, `terminal_status` and `generated_at`
- `test_repeated_targets_must_agree`
- `test_saved_orchestrator_version_is_fixed`: result and manifest both 9.9.9 with a recomputed run ID, and each alone
- `test_saved_older_walker_version_without_a_result`: a held run, a blocked run and a run where that walker returned only errors, each with a recomputed run ID. The expected result waits for the owner's decision.
- `test_saved_correction_link`: the invalid values from WI-5.1.7, with a recomputed run ID

The PRD's "Altered saved results" bullet:

- `test_rounded_percentage_in_every_copy_is_rejected`
- `test_calendar_missing_a_listed_gap_is_rejected`
- `test_clean_history_with_a_false_reason_is_rejected`
- `test_conflicting_snapshot_ids_between_targets_are_rejected`

Public surface:

- `test_public_exports`: exact names, with no attribution name and no `validated_daily_json`

## Evidence and replay expectations

- Validation shows that a result agrees with itself. It does not prove the source content, the calendar or the rolling statistics.
- Numbers are compared exactly.
- A saved interpretation with another walker version is rejected by `validate_for_handoff()`. Replay it with the code of that version.

## Open question for the repository owner

Must a saved run reload when its manifest names an older version of a walker that returned no result in that run? The question has been put to the repository owner and is unanswered. PRD-5.1-v2 records it under "Open questions", with two options:

- **A:** reload it, and treat the manifest version as a record
- **B:** reject it, and require both manifest versions to equal the current constants

Do not choose one in code. Under either answer, WI-5.1.6 does not change: its manifest type accepts any nonblank walker version, and option B would add a run-level check here. A run that holds a result from another walker version is already rejected.

## Stop conditions

- WI-5.1.7 is not on `main`.
- The open question is unanswered, or its rule is not in the PRD.
- A saved rule cannot be checked without retrieval, or needs a private copy of a module or walker rule.
- An upstream validator accepts a contradiction that the PRD requires to be rejected, or rejects a genuine live result. Return the conflict to the PRD author.
- The slice needs a change to v1 or shared infrastructure, `validated_daily_json()` or attribution code.

## Review focus

- One rejection test for each rule, failing for the stated reason
- Live and saved results use one set of routing rules
- No retrieval during reload
- Nothing from the attribution work in the exports, docstring or adoption matrix

## Suggested agent

PM / Coordination Agent until WI-5.1.7 merges and the open question is answered, then Coding Agent.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-5.1-v2 is on `main` (PR #221).
2. **Scope clarity** - Met. Saved-result checks, exports and one matrix note, about 120 source lines.
3. **Dependency clarity** - Fails until WI-5.1.7 merges.
4. **Target location** - Met.
5. **Acceptance clarity** - Met, except for the criterion that waits for the owner's decision.
6. **Test clarity** - Unit and replay tests are named. One expected result waits for the owner's decision.
7. **Evidence / replay** - Met.
8. **Decision closure** - Not met. The question above is with the repository owner and unanswered.
9. **Shared infra** - Met. Canon and adoption impact are stated.
