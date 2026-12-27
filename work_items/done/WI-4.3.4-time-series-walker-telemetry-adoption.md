# WI-4.3.4

## Status

**DONE** - Merged to `main` on 2026-12-27: [PR #224](https://github.com/tomanizer/risk-manager/pull/224). WI-4.3.2 and WI-4.3.3 merged first, in PR #211 and PR #218. The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** on a stack. On 2026-12-25 the repository owner approved building this item on reviewed but unmerged code as well as specs. The branch carries the unmerged WI-4.3.3 code at `1bee298`, which includes WI-4.3.2. This is not merge approval of the result. Merge order is unchanged: WI-4.3.2 and spec `5c40a8e`, then WI-4.3.3, then this item.

## Linked PRD

`docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md`

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

## Purpose

Adopt shared telemetry for the Time Series Walker v1 and update the shared-infrastructure adoption matrix note required by PRD-4.3 after the implemented walker behavior exists.

## Scope

- Add an `emit_operation` call in `assess_time_series` per PRD-4.3 and `docs/shared_infra/telemetry.md`.
- Use shared telemetry helpers for status-to-level behavior; do not invent module-local status mapping.
- Emit only low-cardinality payload fields allowed by PRD-4.3.
- Do not include `RiskChangeProfile`, raw fixture payloads, or large typed model dumps in telemetry.
- Include `walker_version`, taken from `WALKER_VERSION`, in the event as PRD-4.3 requires.
- Add telemetry tests proving success, `ServiceError`, and validation-error behavior.
- Extend `docs/shared_infra/adoption_matrix.md` `src/walkers/` row Notes to mention Time Series Walker telemetry coverage with WI-4.3.4.

## Out of scope

- Changing Time Series Walker classification semantics
- An event from `TimeSeriesAssessment.validate_for_handoff()`, or any change to that method
- Adding new telemetry infrastructure or adapters
- Adding metrics beyond the single PRD-4.3 operation event
- Changing adoption matrix row status
- Adding raw-history-series telemetry
- Adding cross-walker or orchestrator telemetry
- Any changes to `src/modules/risk_analytics/`

## Dependencies

Blocking:

- WI-4.3.3-time-series-walker-classification-logic
- WI-4.3.2-time-series-walker-typed-contracts

Merged prerequisites:

- WI-4.3.1-time-series-walker-v1-implementation-prd

Canon:

- PRD-4.3
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

## Target area

- `src/walkers/time_series/walker.py` <!-- drift-ignore --> (no change to the contracts module)
- `tests/unit/walkers/time_series/` <!-- drift-ignore -->
- `docs/shared_infra/adoption_matrix.md`

## Acceptance criteria

- `assess_time_series` emits the PRD-4.3 telemetry operation using `src.shared.telemetry.emit_operation`.
- Each call that returns a result emits exactly one `assess_time_series` event.
- A call that raises `ValueError`, for an invalid request or a non-finite score, emits no `assess_time_series` event. The PRD states this for the score and defines no status for an invalid request.
- `validate_for_handoff()` emits no event. The no-event tests from WI-4.3.3 pass unchanged.
- Telemetry status mapping follows shared telemetry helpers and PRD-4.3.
- Telemetry payload contains only low-cardinality context fields allowed by the PRD.
- No `RiskChangeProfile` payload, raw series, or typed model dump is emitted.
- Telemetry tests cover success, upstream `ServiceError`, and validation-error paths.
- Existing classification and replay tests still pass unchanged.
- `docs/shared_infra/adoption_matrix.md` `src/walkers/` row Notes mention Time Series Walker telemetry coverage with WI-4.3.4.

## Test intent

- Use the existing operation logging / telemetry test pattern to capture emitted events.
- Assert event name, status, level/status behavior, and low-cardinality payload fields.
- Assert no full `RiskChangeProfile` or raw model payload is present.
- Assert returned `ServiceError` paths emit the expected status, and raised errors propagate without an `assess_time_series` event.
- Count events by operation name. The upstream service writes its own `get_risk_change_profile` event to the same logger.
- Use the default risk fixtures or test-local packs. Do not import scripts.daily_var_fixtures.

## Candidate implementation

Reference only: commit 54e8c43 on codex/daily-var-attribution (3dc2e89).

- **Reuse:** the `emit_operation` call in `walker.py`, which builds the assessment before emitting, and the exact-payload assertions in the telemetry test.
- **Change:** build the three test cases locally instead of with `build_case`, and add the non-finite score case.
- **Adoption matrix:** keep the Quant entry if WI-4.2.6 merged first. List only walkers whose telemetry is on `main` when this item merges.

## Stop conditions

- Stop if telemetry tests require changing classification logic.
- Stop if shared telemetry helpers do not support the PRD-required status mapping.
- Stop if adoption matrix changes would require a broader shared-infra policy update.
- Stop if payload requirements are ambiguous.

## Review focus

- Telemetry discipline and payload minimality
- Shared-infra adoption matrix accuracy
- No behavior/classification scope creep
- Error-path telemetry without error swallowing

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - PRD-4.3 and shared telemetry canon are linked.
2. **Scope clarity** - Telemetry and adoption-matrix note only.
3. **Dependency clarity** - WI-4.3.3 is done (PR #218). It merged first.
4. **Target location** - Walker telemetry tests and adoption matrix are explicit.
5. **Acceptance clarity** - Event, payload, and adoption-note expectations are concrete.
6. **Test clarity** - Telemetry success/error/validation paths are explicit.
7. **Evidence / replay** - Telemetry must not pollute replay payloads or emit large typed models.
8. **Decision closure** - PRD-4.3 closes telemetry requirements.
9. **Shared infra** - This is the adoption slice for the shared telemetry contract.
