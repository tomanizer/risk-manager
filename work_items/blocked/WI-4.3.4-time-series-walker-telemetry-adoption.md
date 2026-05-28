# WI-4.3.4

## Status

**BLOCKED** - depends on WI-4.3.3 landing the implemented Time Series Walker entry point and classification logic.

## Blocker

- WI-4.3.3 must be merged on `main` before telemetry adoption starts.

**Owner:** PM / Coordination Agent promotes this slice to `ready/` after WI-4.3.3 merges.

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
- Add telemetry tests proving success, `ServiceError`, and validation-error behavior.
- Extend `docs/shared_infra/adoption_matrix.md` `src/walkers/` row Notes to mention Time Series Walker telemetry coverage with WI-4.3.4.

## Out of scope

- Changing Time Series Walker classification semantics
- Adding new telemetry infrastructure or adapters
- Adding metrics beyond the single PRD-4.3 operation event
- Changing adoption matrix row status
- Adding raw-history-series telemetry
- Adding cross-walker or orchestrator telemetry
- Any changes to `src/modules/risk_analytics/`

## Dependencies

Blocking:

- WI-4.3.3-time-series-walker-classification-logic

Merged prerequisites:

- WI-4.3.2-time-series-walker-typed-contracts
- WI-4.3.1-time-series-walker-v1-implementation-prd

Canon:

- PRD-4.3
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

## Target area

- `src/walkers/time_series/walker.py` <!-- drift-ignore -->
- `tests/unit/walkers/time_series/` <!-- drift-ignore -->
- `docs/shared_infra/adoption_matrix.md`

## Acceptance criteria

- `assess_time_series` emits the PRD-4.3 telemetry operation using `src.shared.telemetry.emit_operation`.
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
- Assert error paths emit the expected status without swallowing or rewrapping errors.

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
3. **Dependency clarity** - WI-4.3.3 must merge first.
4. **Target location** - Walker telemetry tests and adoption matrix are explicit.
5. **Acceptance clarity** - Event, payload, and adoption-note expectations are concrete.
6. **Test clarity** - Telemetry success/error/validation paths are explicit.
7. **Evidence / replay** - Telemetry must not pollute replay payloads or emit large typed models.
8. **Decision closure** - PRD-4.3 closes telemetry requirements.
9. **Shared infra** - This is the adoption slice for the shared telemetry contract.
