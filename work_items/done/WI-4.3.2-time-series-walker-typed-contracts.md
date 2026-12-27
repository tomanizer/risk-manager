# WI-4.3.2

## Status

**DONE** - Merged to `main` on 2026-12-27: [PR #211](https://github.com/tomanizer/risk-manager/pull/211). The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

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

Create the Time Series Walker v1 package skeleton and typed contract surface before classification behavior lands. This slice defines `TimeSeriesAssessment`, the five closed walker vocabularies, the pinned walker-version constant, and the public entry-point signature with a non-implemented body.

## Scope

- Add `src/walkers/time_series/` package. <!-- drift-ignore -->
- Add package exports in `src/walkers/time_series/__init__.py`. <!-- drift-ignore -->
- Add contract module defining:
  - `TimeSeriesAssessment`
  - `TrendAssessment`
  - `OutlierFlag`
  - `RegimeChangeSignal`
  - `TimeSeriesConfidence`
  - `TimeSeriesCaveatCode`
- Pin `WALKER_VERSION = "time_series-v1.0.0"` at module level.
- Define the public `assess_time_series` entry-point signature exactly as specified in PRD-4.3, with a `NotImplementedError` body.
- Add unit tests for model construction, frozen-model behavior, `extra="forbid"` enforcement, mirrored-field invariants, enum closure, version constant importability, and entry-point presence.

## Out of scope

- Calling `get_risk_change_profile`
- Implementing trend, outlier, regime-change, confidence, caveat, or z-score classification
- Telemetry emission
- Adoption matrix updates
- Replay-determinism tests beyond contract construction and mirrored-field invariants
- New fixtures or fixture-index extensions
- Any change to `src/modules/risk_analytics/`
- A `validate_for_handoff()` method or stub. WI-4.3.3 delivers it. A stub that returns without checking would accept contradictions.

## Dependencies

Merged prerequisites:

- WI-4.3.1-time-series-walker-v1-implementation-prd
- PRD-1.1-v2 implementation stable on `main`

Canon:

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Target area

- `src/walkers/time_series/__init__.py` <!-- drift-ignore -->
- `src/walkers/time_series/contracts.py` or `src/walkers/time_series/contracts/__init__.py` <!-- drift-ignore -->
- `src/walkers/time_series/walker.py` <!-- drift-ignore -->
- `tests/unit/walkers/time_series/test_contracts.py` <!-- drift-ignore -->

## Acceptance criteria

- `src/walkers/time_series/` exists and follows existing walker package conventions. <!-- drift-ignore -->
- `TimeSeriesAssessment` exists as a frozen typed model with `extra="forbid"` and exactly the PRD-4.3 field set.
- `TrendAssessment`, `OutlierFlag`, `RegimeChangeSignal`, `TimeSeriesConfidence`, and `TimeSeriesCaveatCode` exist as closed vocabularies with exactly the PRD-listed members.
- `WALKER_VERSION` exists, equals `time_series-v1.0.0`, and is importable from the package surface.
- `assess_time_series` is importable with the PRD-4.3 signature and raises `NotImplementedError`; no upstream service call is made in this slice.
- `TimeSeriesAssessment` preserves upstream replay metadata by mirroring the nested `RiskChangeProfile` fields required by PRD-4.3 and rejects mismatches via validation.
- Unit tests prove enum closure, model construction, immutability, `extra="forbid"`, mirrored-field validation, version importability, and no behavior implementation.
- No telemetry call is added.

## Test intent

- Construct a representative `RiskChangeProfile`, instantiate `TimeSeriesAssessment`, and assert field typing, frozen behavior, and unknown-field rejection.
- Assert each enum's value set equals the PRD-listed vocabulary exactly.
- Assert mirrored fields such as snapshot/version/generated metadata must match the nested `RiskChangeProfile` where PRD-4.3 requires invariants.
- Assert `assess_time_series` raises `NotImplementedError` before WI-4.3.3.

## Candidate implementation

Reference only: commits d02c3c2 and 362755c on codex/daily-var-attribution (3dc2e89). They follow the PRD text on `main`, except for two extra construction rules. Do not take the final files at 3dc2e89, which contain later slices.

- **Reuse:** the package files, the contract tests and the test package marker. The tests import nothing from WI-5.1.5.
- **Remove:** the constructor check that caveat codes are distinct and sorted, with its test row. PRD-4.3 lists the construction invariants, and this is not one of them.
- **Remove:** `allow_inf_nan=False` on `current_z_score`. The finite-score rule belongs to WI-4.3.3.

## Stop conditions

- Stop if the PRD field list or enum vocabulary appears ambiguous.
- Stop if implementing the entry point requires classification logic or service delegation.
- Stop if telemetry or adoption-matrix work appears necessary to make this slice pass.
- Stop if contract tests require inventing fixtures outside existing risk analytics test patterns.

## Review focus

- Contract fidelity to PRD-4.3
- Strict separation between typed contract introduction and behavior implementation
- Import hygiene: no private risk analytics internals, no `agent_runtime`, no other walker package imports
- No accidental widening of public behavior

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - PRD-4.3 is merged and linked above.
2. **Scope clarity** - Typed contracts and signature only; no classification or telemetry.
3. **Dependency clarity** - WI-4.3.1 is done; upstream `RiskChangeProfile` is stable.
4. **Target location** - Time Series Walker package and tests are explicit.
5. **Acceptance clarity** - Exact model, enum, version, and entry-point expectations are reviewable.
6. **Test clarity** - Unit tests for contracts, enum closure, validation, and signature are explicit.
7. **Evidence / replay** - Mirrored replay metadata invariants are introduced and tested.
8. **Decision closure** - PRD-4.3 closes the v1 contract shape.
9. **Shared infra** - Shared infra canon is linked; implementation/adoption is deferred to WI-4.3.4.
