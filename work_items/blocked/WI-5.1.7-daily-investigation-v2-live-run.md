# WI-5.1.7

## Status

**BLOCKED** - Slice B of the v2 daily run: the live run. The repository owner approved the split on 2026-12-27. This item starts after WI-5.1.6 and WI-1.1.14 merge.

## Blocker

| Blocker | Owner | What clears it |
| --- | --- | --- |
| The v2 types, run identity and routing rules are not on `main` | WI-5.1.6 | WI-5.1.6 merges |
| Building a risk index raises `TypeError` for two kinds of invalid pack, where PRD-1.1-v2 requires `ValueError` | WI-1.1.14 | WI-1.1.14 merges |

The other upstream contracts are on `main`. WI-5.1.6 lists them under "Verified upstream contracts".

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md`

Governing sections: "Entry point and request", "Correction links", "Routing and trust gate" (the calls), including "Expected v2 results for the synthetic cases", and "Telemetry". WI-5.1.6 owns the routing rules, the `RiskUnit` type and the `supersedes_run_id` model field. WI-5.1.8 owns the package export and the adoption matrix note. This matches the PRD's own labels.

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: one new `daily_run_v2` event through the existing `emit_operation`. Shared behaviour does not change and there is no migration. WI-5.1.8 updates the adoption matrix note when v2 becomes public.

## Purpose

Add `start_daily_run_v2`. It applies the control gate, sends eligible targets to both analytical walkers and returns one typed result for every requested target.

## Scope

New module v2.py, using the types and rules from WI-5.1.6:

1. **Request checks** before any lookup, including a full match on `supersedes_run_id` (candidate difference 1, at entry).
2. **Pinned inputs:** build both indexes once from the complete packs, and use those indexes for every call. Pass each validated `index.pack` to `pin_inputs`, never the pack as supplied. Reject a snapshot ID that either pack holds for another date.
3. **Readiness and selection,** with the v1 reason codes.
4. **Control gate** for each selected target, checked with `validate_assessment` and the pinned controls index.
5. **Facts and provisional quality,** with `validate_profile_history` on the summary and history before either analytical walker runs.
6. **Interpretation** of eligible targets only, with `validate_for_handoff()` on each returned result.
7. **Final profile checks** for every selected target, including on holds: shared fields equal the summary, then `validate_profile_history` on the profile (candidate difference 4).
8. **Recorded quality, handoff, driver status, action and completion,** including `partial`, from the WI-5.1.6 functions.
9. **Telemetry:** one `daily_run_v2` event for each returned result, with all three versions (candidate difference 5).

## Out of scope

- Export from the package. Tests import from the submodules.
- Run-level checks, recorded profile fields, repeated-scope checks and saved-result reload (WI-5.1.8)
- A new rule, or a second copy of one from WI-5.1.6, including the `driver_status` and `partial` rules
- The adoption matrix note (WI-5.1.8)
- Any change to v1, a module, a walker or shared infrastructure
- `validated_daily_json()` and all attribution code
- Retries, fallback snapshots, persistence, UI and narrative

## Dependencies

- WI-5.1.6-daily-investigation-v2
- WI-1.1.14-risk-index-error-type

## Target area

Files in plain text do not exist yet.

- `src/orchestrators/daily_risk_investigation/`: new file v2.py
- `tests/integration/orchestrators/daily_risk_investigation/`: new file test_daily_v2.py
- `tests/unit/orchestrators/daily_risk_investigation/`: new file test_daily_v2_request.py, for request and event tests

## Candidate implementation

Reference only: branch codex/daily-var-attribution at 3dc2e89. Take the final `v2.py` and the integration tests, and record the source commits in the PR.

| Commit | Part to draw on |
| --- | --- |
| e01dbc2, 8d9a2e3 | `v2.py` and its integration tests |
| bd88a8d | Integration tests for contradictory evidence. It does not change `v2.py`. |
| 3dc2e89 | Request, scope and pinned-source checks in `v2.py` |

Move the event, invalid-request, untyped-index, altered-pack and cleared-lookup tests here from the candidate's unit file test_daily_v2_replay.py.

Changes needed:

1. **Difference 1, at entry.** The candidate accepts any nonblank `supersedes_run_id`. Require null or a complete run ID.
2. **Difference 4.** The candidate compares the final profile with the summary but never passes it to `validate_profile_history`, so an altered volatility classification is not caught.
3. **Difference 5.** The event omits `quant_version` and `time_series_version`.
4. **Imports.** The candidate tests import v2 from the package. Import from the submodules instead.
5. **Error text.** One candidate test expects the walkers to say "contradicts its profile". The merged walkers say "does not follow from its profile". Change the test, not the walkers.
6. **Inline rules.** The candidate works out `driver_status` and `partial` in `v2.py`. Call the WI-5.1.6 functions instead.
7. **Missing cases.** The candidate has no test for a control snapshot missing from a ready run, a degraded assessment that still proceeds, a run on the first calendar date, a missing prior alongside other gaps, or a walker error in one of several targets.

## Acceptance criteria

Owned PRD criteria:

- Every synthetic case returns the row in "Expected v2 results for the synthetic cases", including `partial` and `degraded`. `corrected` is run with the run ID of `degraded-prior`.
- Every requested target appears once per request, in order, for first, last, all missing, repeated and blocked targets. A run with no assessed target ends in `FAILED_ALL_TARGETS` or `BLOCKED_READINESS`.
- Neither analytical walker is called on a control hold, a degraded current value, or a missing or degraded comparison. Otherwise each is called exactly once per selected target.
- Contradictory control, risk or walker evidence raises `ValueError`. No result is returned and no `daily_run_v2` event is emitted.

Further criteria:

- The signature and defaults match the PRD exactly.
- Every upstream call carries the same date, measure, scope and explicit snapshot ID. An omitted index resolves once, at intake.
- The manifest pins the packs held by the rebuilt indexes. A malformed pack raises `ValueError` before pinning.
- An altered lookup on a supplied index cannot make the evidence differ from the pinned pack.
- On a hold, the target still carries its assessment or error, profile and history, with no interpretation.
- If one walker fails, the other result is kept and still checked. If both fail, the profile is retrieved directly.
- Unequal profiles from the two walkers raise `ValueError`.
- Every selected target's final profile is checked against the summary and by `validate_profile_history`, whichever way it was obtained.
- The event has exactly the PRD fields and shared mapping, with `include_trace_context=False`. Its three versions equal the manifest values in every event, including when no walker runs. It carries no pack, result or evidence.
- `start_daily_run_v2` is not in the package `__all__`.
- The existing v1 source and tests are unchanged and pass.

## Test intent

Integration tests over the real services, except where a test injects a fault.

test_daily_v2.py:

- `test_synthetic_cases_match_the_prd_table`: all ten cases, one row each
- `test_stage_order_and_single_calls`: control gate, then Quant, then Time Series, with explicit pins
- `test_every_requested_target_is_accounted_for`: first, last, all missing and repeated
- `test_blocked_readiness_skips_every_target`: missing snapshot and unsupported measure
- `test_unexpected_selection_error_raises`
- `test_hold_keeps_facts_without_interpretation`
- `test_unusable_comparison_calls_neither_walker`: degraded current row, degraded current snapshot, degraded prior and missing prior
- `test_short_calendar`: 30 dates, with every value the PRD states
- `test_constant_series`: 60 equal values, with every value the PRD states, including both unavailable-score caveats
- `test_prior_values`: zero, missing, first calendar date, and missing alongside other gaps
- `test_control_outcomes`: warning, unknown check, degraded assessment without a hold, missing control context, and a missing control snapshot
- `test_control_hold_beats_a_bad_comparison`
- `test_walker_errors`: Quant only, Time Series only and both
- `test_walker_error_with_mixed_success_across_targets`: one target assessed and one failed
- `test_contradictory_evidence_reaches_no_analytical_walker`: altered assessment, summary and history
- `test_inconsistent_walker_result_raises`: each walker, including a wrong `walker_version` and when the other walker failed
- `test_unequal_walker_profiles_raise`
- `test_altered_live_profile_raises_without_event`: a changed `volatility_regime`, a changed `volatility_change_flag` and a shared field that differs from the summary, each from the walkers and from direct retrieval on a hold

For the walker half of the last test, both walkers must return the same altered profile with matching interpretations. The handoff and equal-profile checks then pass, and the final profile check is what fails. One way is to replace the profile retrieval inside each walker module.

test_daily_v2_request.py:

- `test_invalid_requests_are_rejected_before_lookup`: blank snapshot ID, empty or non-tuple targets, a malformed target, a wrong date or measure type, and an unknown unit
- `test_correction_links`: null, a valid v1 run ID, a valid v2 run ID, blank text, a case key, and a valid run ID followed by a newline
- `test_snapshot_date_mismatch_in_either_pack`
- `test_untyped_or_mismatched_index_is_rejected`
- `test_altered_pack_is_rejected_before_pinning`: includes a set and a frozenset of snapshots and of rows, in each pack
- `test_cleared_lookups_do_not_change_the_result`
- `test_one_event_per_result`: exact fields for `jump`, `failed`, `missing-book` and `blocked`
- `test_event_versions_equal_the_manifest`: with walker results and with no walker run
- `test_rejected_run_emits_no_event`
- `test_v2_is_not_exported_yet`

## Evidence and replay expectations

- The manifest pins both complete packs and all versions in every returned result, including blocked runs.
- Upstream evidence, caveats and typed errors are carried unchanged.
- Repeated live calls with equal inputs return equal results. WI-5.1.8 owns replay in a new process.

## Upstream defect

PRD-5.1-v2 says a malformed pack raises `ValueError`. PRD-1.1-v2 requires the same when a `FixtureIndex` is built from an invalid pack ("Index construction", "Validation error channel" and "Case: invalid source pack").

At df99832 the risk index raises `TypeError` when an unchecked copy of the pack holds a set or frozenset in place of a tuple of snapshots or rows. The pack is still rejected. This is a code defect in the risk module against its merged contract, and no PRD decision is needed. WI-1.1.14 fixes it. Do not catch or convert the error in the orchestrator.

## Stop conditions

- WI-5.1.6 or WI-1.1.14 is not on `main`, or the WI-5.1.6 merged rules cannot produce a PRD result.
- An upstream contract does not meet the need stated in the PRD. Return the conflict to the PRD author.
- The slice needs a change to v1, a module, a walker or shared infrastructure.
- The slice appears to need a package export, `validated_daily_json()` or attribution code.

## Review focus

- The control gate runs first and no later step releases a hold
- Every selected target's final profile is checked, including on holds
- The event is emitted only after the result has been built
- The orchestrator adds no calculation, trust rule or walker classification

## Suggested agent

PM / Coordination Agent until WI-5.1.6 and WI-1.1.14 merge, then Coding Agent.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-5.1-v2 is on `main` (PR #221).
2. **Scope clarity** - Met. One module and its tests, about 250 source lines.
3. **Dependency clarity** - Fails until WI-5.1.6 and WI-1.1.14 merge.
4. **Target location** - Met.
5. **Acceptance clarity** - Met.
6. **Test clarity** - Met. Integration and unit tests are named.
7. **Evidence / replay** - Met.
8. **Decision closure** - Met. The exception type is settled by PRD-1.1-v2, and WI-1.1.14 owns the fix.
9. **Shared infra** - Met. Canon and event impact are stated.
