# WI-5.1.8

## Status

**BLOCKED** - Slice C of the v2 daily run: saved results, replay and public export. The repository owner approved the split on 2026-12-27. WI-5.1.5 to WI-5.1.7 are done. This item starts after the repository owner answers the open question below.

## Blocker

| Blocker | Owner | What clears it |
| --- | --- | --- |
| Must a saved run reload when its manifest names an older version of a walker that returned no result in that run? | Repository owner | The owner decides, and the PRD author adds the rule to "Saved results" |

This is the only blocker. Every other contract is on `main`, and the rest of this item was checked against the merged code at bc04e53. "After the owner answers" lists every line that depends on the answer.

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

In `src/orchestrators/daily_risk_investigation/contracts_v2.py`, add the checks marked "Build" in "Rules and tests". The run-level checks go in a validator on `DailyRunResultV2`, so that building a result and reloading it apply the same rules. Correct the docstrings that say WI-5.1.8 will add these checks.

In the package:

- export `start_daily_run_v2`, `DailyRunResultV2`, `TargetResultV2`, `ReplayManifest`, `PackPin`, `RiskUnit`, `RiskQuality`, `TargetOutcome`, `DriverStatus` and `NextAction`
- keep every v1 export, and add the v2 names to the package docstring
- extend the `src/orchestrators/` note in `docs/shared_infra/adoption_matrix.md` with the `daily_run_v2` event from WI-5.1.7

A caller saves with `model_dump_json()` and reloads with `DailyRunResultV2.model_validate_json()`. Add no other save or load function. `v2.py` and the policy functions need no change.

## Rules and tests

"On `main`" means that `TargetResultV2` or a field limit already enforces the rule. It still needs a rejection test through JSON.

| Rule in "Saved results" | State | Rejection test |
| --- | --- | --- |
| Raw deltas: both keys present, null only as the PRD allows, in `profile` and both walker copies | Build | `test_saved_deltas_must_be_recorded` |
| Raw deltas: a populated delta is a JSON number, not a string or Boolean | Build | `test_saved_deltas_must_be_numbers` |
| Raw `history_points_used`: an integer and not a Boolean, in all three copies | Build | `test_saved_history_count_must_be_an_integer` |
| 1. Run ID recomputed from the stored request and manifest | Build | `test_rule_1_run_id` |
| 2. Profile dates empty when blocked, otherwise nonempty, strictly increasing and ending on `as_of_date` | Build | `test_rule_2_profile_dates` |
| 2. At most 60 profile dates | On `main` | `test_profile_dates_maximum` |
| 3. One target for each candidate, in order | Build | `test_rule_3_targets` |
| 3. Evidence for the run's scope, measure, date and snapshot | Build | `test_rule_3_evidence_scope` |
| 3. Pack versions equal the manifest, for the profile and the assessment | Build | `test_rule_3_pack_versions` |
| 3. The version of each returned walker result equals the manifest | Build | `test_rule_3_walker_versions` |
| 4. Assessment accepted by `validate_assessment` without an index | On `main` | `test_rule_4_control_assessment` |
| 5. Each profile and history accepted by `validate_saved_profile_history` | Build | `test_rule_5_profile_history` |
| 5. All selected pairs together accepted by `validate_saved_profile_sources` | Build | `test_conflicting_snapshot_ids_between_targets_are_rejected` |
| 6. Equal nested profiles, and `validate_for_handoff()` | On `main` | `test_rule_6_walker_evidence` |
| 7. Readiness state and reason codes. A blocked run skips every target with one shared error, and a ready run skips none. | Build | `test_rule_7_readiness` |
| 7. Quality derived again from the profile, history and dates | Build | `test_rule_7_quality` |
| 7. Outcome, control handoff, walker eligibility, final handoff, driver status and action | On `main` | `test_rule_7_target_fields` |
| 7. `assessed_count`, `partial`, `degraded`, `terminal_status` and `generated_at` | Build | `test_rule_7_completion` |
| Repeated targets identical apart from display names | Build | `test_repeated_targets_must_agree` |
| Orchestrator version `2.0.0` in the result and the manifest | Build | `test_saved_orchestrator_version_is_fixed` |
| Request: `run_id` is strict text | Build | `test_run_id_field_is_strict` |
| Request: nonblank `snapshot_id` | Build | `test_saved_snapshot_id_is_not_blank` |
| Request: at least one candidate | On `main` | `test_candidate_targets_minimum` |
| Request: complete `supersedes_run_id` | On `main` | `test_saved_correction_link` |

Three points on sources and limits:

- The number rule for raw deltas comes from PRD-4.2-v2, "Interpretation consistency at handoff". Its table gives this orchestrator slice the check that the three fields were "recorded with valid types in the raw JSON". PRD-5.1-v2 repeats only the key and null rules for deltas.
- The nonblank snapshot ID is the live request rule from "Entry point and request". Building and reloading apply the same rules.
- `run_id` accepts `bytes` and `bytearray` today and converts them to text. `supersedes_run_id` already rejects them.

## Merged signatures

```python
# src.modules.risk_analytics
validate_saved_profile_history(summary: RiskSummary, history: RiskHistorySeries, *, profile_dates: tuple[date, ...]) -> None
validate_saved_profile_sources(evidence: tuple[tuple[RiskSummary, RiskHistorySeries], ...]) -> None
# src.modules.controls_integrity
validate_assessment(assessment: IntegrityAssessment, *, controls_fixture_index: ControlsIntegrityFixtureIndex | None = None) -> None
# replay_v2.py
derive_run_id(as_of_date: date, snapshot_id: str, candidate_targets: tuple[NodeRef, ...], measure_type: MeasureType, unit: RiskUnit, supersedes_run_id: str | None, manifest: ReplayManifest) -> str
# policy_v2.py
comparison_quality(summary: RiskSummary, history: RiskHistorySeries, dates: tuple[date, ...]) -> RiskQuality
terminal_status(readiness: ReadinessState, targets: tuple[TargetResultV2, ...]) -> TerminalRunStatus
is_partial(outcomes: tuple[TargetOutcome, ...]) -> bool
is_degraded(targets: tuple[TargetResultV2, ...]) -> bool
generated_at(targets: tuple[TargetResultV2, ...], as_of_date: date) -> datetime
```

- Pass the profile, not a summary, to `comparison_quality` and to both saved-profile functions.
- Call `validate_saved_profile_history` for each pair before `validate_saved_profile_sources`. Check rule 2 before both.
- Use the constants `ORCHESTRATOR_VERSION` in `replay_v2.py`, and `_READINESS_BLOCKING_STATUS_CODES` and `_READINESS_CANARY_MISSING_NODE_REASON` in `orchestrator.py`.
- `FixtureIndex.node_key(node_ref)` gives the four fields that identify a repeated scope. It reads no index.

## Out of scope

- `validated_daily_json()`, attribution exports, attribution source and attribution text in the package docstring or adoption matrix (candidate difference 3)
- A storage format, file access, persistence or an export helper
- Retrieval, risk calculation or a walker entry-point call during validation
- A second copy of a WI-5.1.6, module or walker rule
- A rule for an undeclared attribute added to an in-memory assessment. It is not in the saved JSON, does not change the run ID, and an undeclared key in saved JSON is already rejected. Any rule belongs in PRD-2.1.
- A tolerance on any saved number
- Any change to v1, a module, a walker or shared infrastructure
- Any claim that a saved result is authentic. Only a replay with the original packs shows that.

## Dependencies

- WI-5.1.7-daily-investigation-v2-live-run (done)

## Target area

The file in plain text does not exist yet.

- `src/orchestrators/daily_risk_investigation/contracts_v2.py`
- `src/orchestrators/daily_risk_investigation/__init__.py`
- `tests/unit/orchestrators/daily_risk_investigation/`: new file test_daily_v2_replay.py
- `tests/unit/orchestrators/daily_risk_investigation/test_contracts_v2.py`
- `tests/unit/orchestrators/daily_risk_investigation/test_daily_v2_request.py`
- `docs/shared_infra/adoption_matrix.md`

Three existing v2 tests must change with this slice. A scratch version of the new checks broke only these:

- `test_models_are_frozen_and_reject_unknown_fields` and `test_supersedes_run_id_field` build a run with a placeholder run ID. Derive the real one.
- `test_event_versions_equal_the_manifest` builds a run with invented versions, including the orchestrator version. See "After the owner answers".

Also remove `test_v2_is_not_exported_yet`, which `test_public_exports` replaces. The v1 tests do not change.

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
6. **Policy call.** The candidate calls `terminal_status(targets, blocked, count)`. Use the merged signature.
7. **Missing cases.** The candidate does not check raw deltas for strings or Booleans. It has no rejection test for an altered `outcome`, `driver_status` or walker eligibility, a Boolean `history_points_used`, more than 60 profile dates, a pack version that differs from the manifest, or a walker version that differs from the manifest.

## Acceptance criteria

Owned PRD criteria:

- Every result returned for the ten synthetic cases reloads from its JSON as an equal object. No fixture, index, service retrieval or walker entry point is used.
- Every rule in "Saved results" has a rejection test that fails for that rule.
- v1 results, run IDs and events are unchanged. The existing v1 source and tests are unchanged and pass.

Further criteria:

- Building a result and reloading it apply the same rules. Every contradiction raises `ValueError`.
- A missing delta key, a delta that is null when it should be populated, a delta that is a Boolean or string, and a `history_points_used` that is a Boolean, string or float are each rejected in all three profile copies.
- A result or manifest with any orchestrator version other than `2.0.0` is rejected, even with a recomputed run ID.
- A saved run whose manifest names an older version of a walker that returned no result follows the rule added after the owner's decision (see "After the owner answers"). A run that holds a result from another version of that walker is rejected in every case.
- `run_id` accepts only a string that is a complete run ID. Bytes are rejected, as for `supersedes_run_id`.
- A run needs a nonblank snapshot ID and at least one candidate target, and has at most 60 profile dates.
- An invalid `supersedes_run_id` is rejected on reload, even with a recomputed run ID.
- Repeated targets that differ only in display name are accepted. Any other difference is rejected.
- Equal inputs give byte-identical result JSON in the same process and in a new one.
- Through the public entry point, changed pack content, versions or calendar under one snapshot ID gives a new run ID.
- The package exports the ten v2 names in "Scope" and every existing v1 name, and nothing else. The package contains no `validated_daily_json` and no attribution code.
- The adoption matrix note names the v2 event and WI-5.1.7, and does not mention attribution.

## Test intent

Unit and replay tests in test_daily_v2_replay.py. Reload tests patch the retrieval functions, pack loaders and walker entry points to fail if called. Rejection tests start from the JSON of a genuine result, recompute the run ID when they change the request or manifest, and match the error of the rule they name.

Acceptance and replay:

- `test_synthetic_cases_reload_equal_without_retrieval`: all ten cases
- `test_replay_in_a_new_process_is_byte_identical`: all ten cases through the package export, in new processes with different `PYTHONHASHSEED` values
- `test_reused_snapshot_id_gives_a_new_run_id`: risk values, control evidence, calendar, pack versions and walker versions. The walker-version part depends on the owner's answer. The orchestrator version is fixed, so `test_replay_v2.py` covers its effect on the ID.
- `test_correction_does_not_change_the_earlier_result`

Rejection:

- `test_saved_deltas_must_be_recorded`: each delta missing or null, in each of the three copies, plus the accepted null forms for a missing and a zero prior
- `test_saved_deltas_must_be_numbers`: a string, `true` and `false`, in each copy. Use changes of exactly 1 and 0 for the Booleans, because the risk model converts them to those numbers.
- `test_saved_history_count_must_be_an_integer`: Boolean, string and float, in each copy
- `test_run_id_field_is_strict`: `bytes` and `bytearray` holding a complete run ID are rejected in both run ID fields
- `test_candidate_targets_minimum`: an empty tuple is rejected by the field limit, and one target is accepted
- `test_profile_dates_maximum`: 60 dates are accepted, and 61 are rejected by the field limit
- `test_saved_snapshot_id_is_not_blank`: a blocked run with a blank snapshot ID
- `test_rule_1_run_id`: an altered run ID, and an altered request field and manifest field without a new ID
- `test_rule_2_profile_dates`: empty on a ready run, populated on a blocked run, unordered, repeated and a wrong last date
- `test_rule_3_targets`: missing, extra and reordered targets, and a changed display name
- `test_rule_3_evidence_scope`: wrong scope, measure, date and snapshot
- `test_rule_3_pack_versions`: `data_version` and `service_version`, for each pack
- `test_rule_3_walker_versions`: the manifest names another version of a walker that returned a result, for each walker, including when the other walker returned an error
- `test_rule_4_control_assessment`
- `test_rule_5_profile_history`: an altered current value, prior value and observation count
- `test_rule_6_walker_evidence`: unequal nested profile, and a failed handoff check for each walker
- `test_rule_7_readiness`: a wrong state, a wrong or missing reason code, two different errors in a blocked run, and a skipped target in a ready run
- `test_rule_7_quality`: `HISTORY_LIMITED` recorded as `USABLE`, with every later field made consistent with it
- `test_rule_7_target_fields`: one case each for outcome, control handoff, walker eligibility, final handoff, driver status and action
- `test_rule_7_completion`: one case each for `assessed_count`, `partial`, `degraded`, `terminal_status` and `generated_at`
- `test_repeated_targets_must_agree`: accepted with different display names, and rejected when one repeat has a walker error or is excluded
- `test_saved_orchestrator_version_is_fixed`: result and manifest both 9.9.9 with a recomputed run ID, and each alone
- `test_saved_older_walker_version_without_a_result`: see "After the owner answers"
- `test_saved_correction_link`: the invalid values from WI-5.1.7, with a recomputed run ID

The PRD's "Altered saved results" bullet:

- `test_rounded_percentage_in_every_copy_is_rejected`
- `test_calendar_missing_a_listed_gap_is_rejected`
- `test_clean_history_with_a_false_reason_is_rejected`
- `test_conflicting_snapshot_ids_between_targets_are_rejected`

Public surface:

- `test_public_exports`: the ten v2 names and eight v1 names exactly, with no attribution name and no `validated_daily_json`

## Evidence and replay expectations

- Validation shows that a result agrees with itself. It does not prove the source content, the calendar or the rolling statistics. An altered interior history value, evidence reference or service error text can pass. Only a replay finds it.
- Fields that a model fills or trims without changing the result, such as a null `node_level`, may reload as an equal object. The PRD requires a raw check only for the three risk fields above.
- Numbers are compared exactly.
- A saved interpretation with another walker version is rejected by `validate_for_handoff()`. Replay it with the code of that version.

## Open question for the repository owner

Must a saved run reload when its manifest names an older version of a walker that returned no result in that run? The question has been put to the repository owner and is unanswered. PRD-5.1-v2 records it under "Open questions", with two options:

- **A:** reload it, and treat the manifest version as a record
- **B:** reject it, and require both manifest versions to equal the current constants

Do not choose one in code. A run that holds a result from another walker version is already settled: it is rejected.

## After the owner answers

Only these lines depend on the answer. Everything else in this item stays.

| Place | Option A: reload | Option B: reject |
| --- | --- | --- |
| PRD-5.1-v2 "Saved results", new sentence for the PRD author to add | "A manifest walker version is a record. Compare it with the current constant only through a returned result from that walker." | "Both manifest walker versions must equal the current constants, even when that walker returned no result." |
| Source | No added check. `test_rule_3_walker_versions` covers the comparison. | One added check on `DailyRunResultV2`: `quant_version` and `time_series_version` equal `QUANT_WALKER_VERSION` and the Time Series `WALKER_VERSION` |
| "Rules and tests" table | No added row | One row: "Manifest walker versions equal the current constants", Build, `test_saved_older_walker_version_without_a_result` |
| Acceptance criterion on an older walker version | "... reloads as an equal object" | "... is rejected, even with a recomputed run ID" |
| `test_saved_older_walker_version_without_a_result`, for each walker: control hold, unusable comparison, control error, all excluded, blocked, that walker failed, both walkers failed | Each reloads as an equal object | Each is rejected by the added check |
| `test_event_versions_equal_the_manifest` | Keep the invented walker versions on the blocked run, and keep orchestrator version `2.0.0` | An invented version can no longer build a run. Patch the walker constants in `replay_v2.py` and wherever the new check reads them, on the blocked run. |
| Walker versions in `test_reused_snapshot_id_gives_a_new_run_id` | Patch the constants in `replay_v2.py`, on a run where no walker runs | The same, and also where the new check reads them |

Neither option changes `ReplayManifest`, which accepts any nonblank walker version, or any policy function.

Then, for either option:

1. The PRD author adds the sentence, closes the question under "Open questions" and updates the status line.
2. Fill in the lines above, and delete this section and the question section.
3. Set the status to READY with no blocker, mark criteria 5, 6 and 8 as met, and move the file to ready/.
4. Remove the question from the registry and regenerate the dashboard.

## Stop conditions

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

PM / Coordination Agent until the open question is answered, then Coding Agent.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-5.1-v2 is on `main` (PR #221).
2. **Scope clarity** - Met. Saved-result checks, exports and one matrix note, about 130 source lines. It is one reviewable PR.
3. **Dependency clarity** - Met. WI-5.1.7 is done (PR #234), and the merged signatures are listed above.
4. **Target location** - Met.
5. **Acceptance clarity** - Met, except for the criterion that waits for the owner's decision.
6. **Test clarity** - Met, except for the expected results that wait for the owner's decision. Unit and replay tests are named.
7. **Evidence / replay** - Met.
8. **Decision closure** - Not met. The question above is with the repository owner and unanswered. No other decision is open.
9. **Shared infra** - Met. Canon and adoption impact are stated.
