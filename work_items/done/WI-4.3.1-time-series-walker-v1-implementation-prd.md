# WI-4.3.1

## Status

**DONE** - PRD-4.3 exists on `main` as `docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md` and is marked Ready for implementation.

## Blocker

- None. Work complete.

## Linked PRD

`docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md`

Upstream service contract: `docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`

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

Record the completed PRD-authoring slice for Time Series Walker v1. PRD-4.3 defines the implementation-ready contract for the Time Series Walker v1, including typed output, classification vocabularies, deterministic inference rules, telemetry requirements, downstream consumer contract, and implementation work-item decomposition.

## Completion evidence on `main`

- `docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md` exists and is marked Ready for implementation.
- The PRD records the bounded sequence WI-4.3.1 through WI-4.3.4.
- The PRD closes v1 decisions for the walker output shape, upstream dependency, import rules, telemetry discipline, and out-of-scope behavior.

## Scope

- Author and merge PRD-4.3: Time Series Walker v1.
- Specify the `TimeSeriesAssessment | ServiceError` output contract.
- Specify the five closed walker vocabularies and deterministic inference rules.
- Specify the `assess_time_series` entry point and public upstream dependency on `get_risk_change_profile`.
- Specify the implementation sequence WI-4.3.2 through WI-4.3.4.

## Out of scope

- Creating `src/walkers/time_series/` <!-- drift-ignore -->
- Implementing typed contracts or entry-point logic
- Adding telemetry implementation
- Updating adoption matrix notes
- Any change to PRD-1.1-v2 risk analytics semantics

## Dependencies

Merged prerequisites:

- PRD-1.1-v2 risk summary service implementation is stable on `main`
- PRD-4.1 Data Controller Walker v1 pattern is stable
- PRD-4.2 Quant Walker pattern is stable

Canon:

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Target area

- `docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md`
- `work_items/done/WI-4.3.1-time-series-walker-v1-implementation-prd.md`

## Acceptance criteria

- PRD-4.3 exists under `docs/prds/phase-2/`.
- PRD-4.3 status is Ready for implementation.
- The PRD defines `TimeSeriesAssessment`, all supporting vocabularies, entry-point behavior, upstream dependency, import rules, telemetry requirements, issue decomposition, and downstream consumer contract.
- The PRD explicitly defers out-of-scope v2+ behavior and does not leave v1 implementation semantics to coding judgment.

## Test intent

Documentation-only: review PRD-4.3 against PRD-1.1-v2, ADR-001 through ADR-004, walker charters, and Module 1 roadmap/registry expectations.

## Review focus

- Implementation readiness
- Closed v1 vocabularies and deterministic inference rules
- No product-code implementation hidden in the PRD slice
- Clear decomposition into WI-4.3.2, WI-4.3.3, and WI-4.3.4

## Suggested agent

PRD / Spec Author

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - PRD-4.3 is the deliverable and exists.
2. **Scope clarity** - PRD authoring only.
3. **Dependency clarity** - Upstream service and sibling walker patterns are stable.
4. **Target location** - PRD file and lifecycle work-item file are explicit.
5. **Acceptance clarity** - PRD completeness is reviewable.
6. **Test clarity** - Documentation review only.
7. **Evidence / replay** - PRD specifies replay/version expectations for downstream coding.
8. **Decision closure** - V1 implementation decisions are closed in the PRD.
9. **Shared infra** - Telemetry and adoption matrix requirements are specified for downstream implementation.
