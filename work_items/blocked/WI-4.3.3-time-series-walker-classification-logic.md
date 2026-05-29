# WI-4.3.3

## Status

**BLOCKED** - depends on WI-4.3.2 landing the Time Series Walker package skeleton and typed contracts.

## Blocker

- WI-4.3.2 must be merged on `main` before coding starts.

**Owner:** PM / Coordination Agent promotes this slice to `ready/` after WI-4.3.2 merges.

## Linked PRD

`docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md`

Upstream service semantics: `docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`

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

Implement the Time Series Walker v1 entry point and deterministic classification logic over `RiskChangeProfile`, returning `TimeSeriesAssessment | ServiceError` per PRD-4.3 while preserving upstream service semantics.

## Scope

- Implement `assess_time_series` to call exactly one upstream function: `get_risk_change_profile`.
- Pass through `ServiceError` unchanged.
- Let request-validation `ValueError` propagate unchanged.
- Construct `TimeSeriesAssessment` for successful `RiskChangeProfile` results.
- Implement the PRD-4.3 deterministic rules for:
  - current z-score derivation
  - `TrendAssessment`
  - `OutlierFlag`
  - `RegimeChangeSignal`
  - volatility direction from upstream `VolatilityChangeFlag`
  - `TimeSeriesConfidence`
  - `TimeSeriesCaveatCode`
- Set `generated_at` equal to `risk_change_profile.generated_at`; do not use wall-clock time.
- Add parity tests, classification truth-table tests, mirrored-field invariant tests, and replay-determinism tests.

## Out of scope

- Telemetry emission
- Adoption matrix updates
- Calling `get_risk_history`, `get_risk_summary`, or `get_risk_delta`
- Data Controller Walker trust-gate consumption
- Cross-walker synthesis
- Narrative text or recommended-next-step prose
- Multi-target, multi-measure, or batch invocation
- Any change to `src/modules/risk_analytics/`

## Dependencies

Blocking:

- WI-4.3.2-time-series-walker-typed-contracts

Merged prerequisites:

- WI-4.3.1-time-series-walker-v1-implementation-prd

Canon:

- PRD-4.3
- PRD-1.1-v2
- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Target area

- `src/walkers/time_series/walker.py` <!-- drift-ignore -->
- `src/walkers/time_series/contracts.py` only for narrow validation corrections if tests reveal a contract bug <!-- drift-ignore -->
- `src/walkers/time_series/__init__.py` only for exports if needed <!-- drift-ignore -->
- `tests/unit/walkers/time_series/` <!-- drift-ignore -->
- `tests/replay/` only if replay-determinism coverage follows existing replay patterns better than unit tests

## Acceptance criteria

- `assess_time_series` calls `get_risk_change_profile` exactly once per invocation.
- `ServiceError` results are returned unchanged.
- `ValueError` from upstream validation propagates unchanged.
- Successful calls return `TimeSeriesAssessment` populated per PRD-4.3.
- Classification rules match PRD-4.3 exactly, including rule precedence and thresholds.
- No private risk analytics helpers are imported.
- No other walker package or `agent_runtime` is imported.
- `generated_at`, snapshot, and version metadata are deterministic and mirror upstream fields per PRD-4.3.
- Tests cover every enum value and documented classification branch.
- Replay-determinism tests prove equal upstream input produces equal walker output.
- No telemetry call is added in this slice.

## Test intent

- Mock or fixture-drive `get_risk_change_profile` to assert one-call delegation and error pass-through.
- Add classification truth-table tests for trend, outlier, regime-change, volatility direction, confidence, and caveat-code rules.
- Add parity tests proving unchanged upstream error behavior.
- Add replay-determinism tests proving repeated invocation over identical fixture context yields equal output.
- Add import hygiene checks if the repository has an established pattern for walker import boundaries.

## Stop conditions

- Stop if a PRD-4.3 rule is ambiguous or internally contradictory.
- Stop if implementing a rule requires raw `RiskHistorySeries` access.
- Stop if telemetry appears necessary to satisfy behavior tests.
- Stop if risk analytics service semantics need to change.

## Review focus

- Exact PRD-4.3 rule fidelity
- One upstream call only
- Error and validation pass-through
- No telemetry or adoption-matrix scope leakage
- Replay determinism and mirrored-field invariants

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - PRD-4.3 is linked and stable.
2. **Scope clarity** - Entry-point behavior and classification only; no telemetry.
3. **Dependency clarity** - WI-4.3.2 must merge first.
4. **Target location** - Time Series Walker package and tests are explicit.
5. **Acceptance clarity** - Classification, delegation, error, and replay criteria are concrete.
6. **Test clarity** - Truth-table, parity, and replay tests are explicit.
7. **Evidence / replay** - Replay-determinism expectations are explicit.
8. **Decision closure** - PRD-4.3 closes all v1 inference decisions.
9. **Shared infra** - Telemetry shared-infra adoption is deferred to WI-4.3.4.
