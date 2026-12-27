# WI-5.1.6

## Status

**BLOCKED** - PRD-5.1-v2 allows this item to start only after WI-5.1.5 and every contract in its "Dependencies and sequencing" table are on `main`. None of them is there yet. The item is also too large for one PR and needs an approved split.

## Blocker

### Contracts from the PRD dependency table

"Not accepted" means that no merged PRD defines the contract.

| Contract | Owner | State | What clears it |
| --- | --- | --- | --- |
| Validated source observations, snapshot flags, replay identifiers and index construction | PRD-1.1-v2, WI-1.1.12 | Drafted, not accepted | PRD-1.1-v2 defines the rules, then WI-1.1.12 is implemented and merged |
| Validated control input, and `validate_assessment` with and without a controls index | PRD-2.1, WI-2.1.7 | Drafted, not accepted | PRD-2.1 defines both, then WI-2.1.7 is implemented and merged |
| `PROFILE_WINDOW_DAYS` | PRD-1.1-v2, WI-1.1.13 | Not accepted | PRD-1.1-v2 defines it, then WI-1.1.13 is implemented and merged |
| `get_profile_dates` | PRD-1.1-v2, WI-1.1.13 | Not accepted | As above |
| `validate_profile_history` | PRD-1.1-v2, WI-1.1.13 | Not accepted | As above |
| `validate_saved_profile_history` | PRD-1.1-v2, WI-1.1.13 | Not accepted | As above |
| `validate_saved_profile_sources` | PRD-1.1-v2, WI-1.1.13 | Not accepted | As above |
| `summarize_change` returning `QuantInterpretation`, with telemetry and replay tests | PRD-4.2-v2, WI-4.2.5 to WI-4.2.7 | Accepted, not implemented | WI-4.2.5, WI-4.2.6 and WI-4.2.7 merge in order. Their typed-contract prerequisite, WI-4.2.4, is already merged. |
| `assess_time_series` returning `TimeSeriesAssessment`, with telemetry | PRD-4.3, WI-4.3.2 to WI-4.3.4 | Accepted, not implemented | WI-4.3.2, WI-4.3.3 and WI-4.3.4 merge in order |
| `QuantInterpretation.validate_for_handoff()` | PRD-4.2-v2, planned for WI-4.2.5 | Not accepted | PRD-4.2-v2 defines it, WI-4.2.5 is updated to include it, then WI-4.2.5 merges |
| `TimeSeriesAssessment.validate_for_handoff()` | PRD-4.3, planned for WI-4.3.3 | Not accepted | PRD-4.3 defines it, WI-4.3.3 is updated to include it, then WI-4.3.3 merges |

The PRD / Spec Author owns each contract definition, the Issue Planner creates or updates the work items, the Coding Agent implements them, and a human decides each merge. WI-1.1.12, WI-1.1.13 and WI-2.1.7 have no work-item file at the spec commit. Candidate code and drafts exist on the local branch codex/daily-var-attribution, but unmerged code does not clear a row.

**Stale lifecycle state, not a code blocker:** WI-4.2.4 merged in PR #193 (2134d2a), but its file is still in `work_items/in_progress/`, and WI-4.2.5 still names it as a blocker. PM should correct both.

### Other blockers

| Blocker | Owner | What clears it |
| --- | --- | --- |
| PRD-5.1-v2 is not on `main` | Human | It passed independent contract review and awaits merge |
| The PRD points and human decisions below are open | PRD / Spec Author and human | Each one is settled in the PRD |
| WI-5.1.5 is not implemented on `main` | Coding Agent, Review Agent, then human | WI-5.1.5 merges |
| The split below is not approved | PM, with the PRD / Spec Author if the PRD's decomposition guidance must change | PM records the decision and has work items with approved IDs created |

### PRD points to settle before this item becomes ready

Raised by the independent contract review. **Owner:** PRD / Spec Author. Line numbers refer to PRD-5.1-v2 at c9c0a5a.

1. **Re-derived fields (line 455, rule 7):** also name `outcome`, `readiness_state` and `readiness_reason_codes` among the fields that must equal the live rules' result.
2. **When quality is final (lines 336-348):** say that quality is finalised after profile retrieval. The volatility classifications used by `HISTORY_LIMITED` are on the profile, which is retrieved after the first quality check.
3. **Telemetry (line 461):** settle `walker_version` in the `daily_run_v2` event. The current field list omits it, and a run can use two analytical walkers.
4. **Time Series version (line 432):** say where `time_series_version` comes from when no walker runs. The manifest requires it in every run.
5. **Run ID validation (line 256):** require a full match. In Python's `re`, `$` also matches before a trailing newline, so the written pattern can accept an invalid ID.

### Human decisions

1. **Degraded control warning:** may a target whose control result is a degraded warning still receive a caveated interpretation? The current text allows it through `PROCEED_WITH_CAVEAT`, as v1 does for the handoff.
2. **Time Series outlier with low Quant significance:** should the action stay `REVIEW_MOVE`? The current text says yes, because Time Series classifications do not change the action.

If either answer differs from the current text, the PRD must change before coding.

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md`

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: one new `daily_run_v2` event through the existing `emit_operation`, and an extended `src/orchestrators/` note in the adoption matrix. Shared behaviour does not change and there is no migration.

## Purpose

Add `start_daily_run_v2`, which applies the control gate, routes eligible targets to both walkers and returns a replayable typed result with one follow-up action for every requested target.

## Scope

The PRD sections marked WI-5.1.6: entry point, result contract, routing and trust gate, run identity, saved results and telemetry.

## Out of scope

- Any change to v1 results, run IDs, operation names, gate precedence or events
- New calculations, trust rules or walker classifications in the orchestrator
- Private substitutes for a missing upstream contract
- UI, reports, narrative, approval and persistence
- `validated_daily_json()`, a candidate export helper that PRD-5.1-v2 does not define
- The attribution follow-up, which belongs to PRD-1.3 and WI-1.3.3 on the candidate branch

The last two need their own accepted contract. Do not carry them into any slice of this item.

## Dependencies

- WI-5.1.4-replay-determinism-tests
- WI-5.1.5-daily-var-fixtures
- WI-1.1.12-risk-observation-validation
- WI-1.1.13-profile-calendar-window
- WI-2.1.7-control-input-validation
- WI-4.2.7-quant-walker-v2-replay-determinism-tests
- WI-4.3.4-time-series-walker-telemetry-adoption

WI-5.1.4 is done. The last two carry the earlier Quant and Time Series work items in their sequences.

## Target area

- `src/orchestrators/daily_risk_investigation/`
- `tests/unit/orchestrators/daily_risk_investigation/`
- `tests/integration/orchestrators/daily_risk_investigation/`
- `docs/shared_infra/adoption_matrix.md`

## Candidate implementation

The candidate is on codex/daily-var-attribution at 3dc2e89. Seven commits are labelled WI-5.1.6: e01dbc2, 8d9a2e3, bd88a8d, 314f00f, 715f15f, f0c3563 and 3dc2e89.

The often-quoted figure of about 2,050 added lines is the net change to the orchestrator source, its tests and the adoption matrix at 3dc2e89 (2,052 added). It includes 551 lines of attribution source and tests from WI-1.3.3. About 1,500 lines belong to this item:

| File at 3dc2e89 | Added lines |
| --- | --- |
| `contracts_v2.py` | 256 |
| `policy_v2.py` | 134 |
| `replay_v2.py` | 84 |
| `v2.py` | 254 |
| `test_daily_v2.py` (integration) | 334 |
| `test_daily_v2_replay.py` (unit) | 413 |
| `__init__.py` and the adoption matrix | 26, including attribution text to remove |

Known differences from PRD-5.1-v2, to fix when the code is reused:

1. `supersedes_run_id` accepts any nonblank text. A probe run accepted `degraded-prior` and `drun_xyz`. The PRD requires null or a complete run ID, at entry and on reload. Use a full match (see PRD point 5).
2. A saved result with `orchestrator_version` 9.9.9 reloads if its run ID is recomputed. The PRD fixes the version of this contract at `2.0.0`.
3. `validated_daily_json()` and the attribution exports must be removed.

The probe also ran all ten synthetic cases. Quality, final handoff, driver, action, terminal status, `partial` and `degraded` matched the PRD table. `corrected` was run without its correction link. This was not a full review.

## Proposed decomposition

**Proposal only.** The slice labels are not work-item IDs. PM must approve the split and assign IDs before any file is created. The order is A, B, C. Each slice is one PR and starts after the previous one merges.

The commits cannot be assigned whole to slices: e01dbc2 and 8d9a2e3 each touch every layer, and f0c3563 also edits attribution code. Take the final file content at 3dc2e89, divide it as shown, and record the source commits in each PR.

### Slice A: contracts, identity and routing policy

- **Outcome:** frozen v2 types, run identity and pure routing rules. A target result that contradicts its own evidence cannot be built.
- **Files:** `replay_v2.py` and `policy_v2.py` in full. From `contracts_v2.py`, all fields of `TargetResultV2` and `DailyRunResultV2`, plus `TargetResultV2.validate_evidence`.
- **Source commits:** e01dbc2, 8d9a2e3, the walker handoff checks in bd88a8d, strict field types in f0c3563, and the nonblank version rule in 3dc2e89.
- **Boundary:** no service or walker entry point is called, no event is emitted and nothing is exported from the package. Includes difference 1 for the model field.
- **Tests:** new unit tests for each routing table row, enum closure, frozen models, unknown fields, digest and run ID sensitivity. The candidate tests mostly go through the live run, so these must be written.
- **Size:** about 400 source lines plus tests.

### Slice B: live run

- **Outcome:** `start_daily_run_v2` returns the PRD result for live inputs.
- **Files:** `v2.py` and `test_daily_v2.py`.
- **Source commits:** the `v2.py` and integration-test parts of e01dbc2, 8d9a2e3, bd88a8d and 3dc2e89.
- **Boundary:** request checks, readiness, selection, control gate, pinned evidence checks, walker calls and the telemetry event. Not yet exported from the package, because the full result rules arrive in slice C. Includes difference 1 at entry.
- **Tests:** all ten synthetic cases, the live items in the PRD's "Test intent", contradiction injection before walker calls, one event with no payload, and unchanged v1 results. Move the event and invalid-input tests here from `test_daily_v2_replay.py`.
- **Size:** about 250 source lines plus about 400 test lines.

### Slice C: saved results, replay and public export

- **Outcome:** a saved result reloads under the same rules as a live one, and v2 becomes public.
- **Files:** the rest of `contracts_v2.py` (recorded profile fields, run-level checks, repeated scopes, readiness and completion), `__init__.py`, the rest of `test_daily_v2_replay.py`, and the adoption matrix note.
- **Source commits:** the run-level parts of e01dbc2 and 8d9a2e3, the recorded-delta check in bd88a8d, 314f00f and 715f15f without `validated_daily_json()`, the `history_points_used` check in f0c3563, and the matching tests in 3dc2e89.
- **Boundary:** no retrieval, calculation or walker entry-point call during reload. No attribution code. Includes differences 2 and 3.
- **Tests:** one rejection test for each rule in "Saved results", replay in a new process, and identity changes under a reused snapshot ID.
- **Size:** about 120 source lines plus about 400 test lines.

This order keeps v2 private until saved-result validation is present, so `main` never offers a public v2 result with weaker guarantees than the PRD.

## Acceptance criteria

The WI-5.1.6 list in the PRD's "Acceptance criteria" applies in full after slice C.

| PRD criterion | Slice |
| --- | --- |
| Every synthetic case returns its expected v2 result | B |
| Every requested target is accounted for in order, and no run without an assessed target completes cleanly | B, rechecked on reload in C |
| No walker call on a hold, degraded current value, or missing or degraded comparison | B |
| Contradictory evidence raises `ValueError` before it affects a result | A for target results, B for live inputs, C for run results |
| No result names a cause, and a held target never receives `REQUEST_ATTRIBUTION` | A for the rules, B for results |
| Reused snapshot IDs with changed content give a new run ID | A for the function, C end to end |
| Saved results reload without retrieval, with a rejection test for every rule | C |
| v1 results, run IDs and events are unchanged | Every slice |

## Test intent

Unit, integration and replay tests as allocated above. Every item in the PRD's "Test intent for WI-5.1.6" must have a named test by the end of slice C.

## Evidence and replay expectations

- Pin the complete packs and all component versions in the manifest, even when no walker runs.
- Keep upstream evidence, caveats and typed errors unchanged in the result, including on holds.
- Equal inputs give byte-identical JSON in a new process.

## Stop conditions

- Any row in the blocker table is not cleared, or its accepted contract does not meet the PRD's stated need. Return the conflict to the PRD author.
- A slice needs a private copy of an upstream rule, a change to v1, or a change to shared infrastructure.
- A slice needs `validated_daily_json()` or attribution code.
- The split has not been approved, or a PRD point or human decision above is still open.

## Review focus

- The control gate runs first and no later step releases a hold.
- Facts stay visible on holds without interpretation.
- Live and saved results use one set of routing rules.
- The orchestrator adds no calculation, trust rule or walker classification.

## Suggested agent

PM / Coordination Agent for the split and dependency tracking. Coding Agent only after unblock.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Fails until PRD-5.1-v2 is merged and the listed points are settled.
2. **Scope clarity** - Scope is explicit, but the item is too large for one PR until the split is approved.
3. **Dependency clarity** - Fails. Dependencies are listed and unresolved.
4. **Target location** - Met.
5. **Acceptance clarity** - Met through the PRD and the slice table.
6. **Test clarity** - Met at item level. Each approved slice needs its own list.
7. **Evidence / replay** - Met.
8. **Decision closure** - Fails. Two human decisions, five PRD points and the upstream contracts remain open.
9. **Shared infra** - Met. Canon and adoption impact are stated.
