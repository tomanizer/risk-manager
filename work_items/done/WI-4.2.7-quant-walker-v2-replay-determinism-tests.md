# WI-4.2.7

## Status

**DONE** - Merged to `main` on 2026-12-27: [PR #227](https://github.com/tomanizer/risk-manager/pull/227). WI-4.2.5 and WI-4.2.6 merged first, in PR #225 and PR #226. The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** on a stack. On 2026-12-25 the repository owner approved building this item on reviewed but unmerged code as well as specs. The branch carries the unmerged WI-4.2.5 code (`4b91018`) and WI-4.2.6 code (`5ad975a`), each of which passed independent review. This is not merge approval of the result. Merge order is unchanged: the PRD changes, WI-4.2.5, WI-4.2.6, then this item.

## Linked PRD

`docs/prds/phase-2/PRD-4.2-quant-walker-v2.md`

Public entry point under test: `src/walkers/quant/walker.py` via `from src.walkers.quant import summarize_change`.

## Linked ADRs

- ADR-002
- ADR-003

## Linked shared infra

- `docs/shared_infra/index.md`

## Purpose

Add the focused replay-determinism test suite for Quant Walker v2 so the public `summarize_change` entry point is proven stable across repeated identical invocations over the contracted upstream status surface.

## Scope

- Add replay-style equality tests that invoke `summarize_change` twice with identical arguments and identical fixture-index state and assert equal `QuantInterpretation` outputs.
- Cover `OK`, `DEGRADED` and `MISSING_COMPARE` results from the service.
- Cover `MISSING_HISTORY` with a constructed profile returned by a patched upstream call. The service cannot currently return this status.
- Cover both `INSUFFICIENT_HISTORY` volatility fields.
- Assert `walker_version` is identical across repeated invocations.

## Out of scope

- Any new implementation logic in `src/walkers/quant/` unless a minimal public-surface import fix is strictly required for the test to execute
- Telemetry assertions or adoption-matrix changes
- New fixture files or fixture-index extensions. In-memory packs local to the tests are allowed.
- Re-testing the full inference-rule matrix or `validate_for_handoff()`, both owned by WI-4.2.5

## Dependencies

Blocking:

- WI-4.2.6-quant-walker-v2-telemetry-adoption

Merged prerequisites implied by sequence:

- WI-4.2.5-quant-walker-v2-interpretive-logic

Canon (not WI-gated):

- ADR-002
- ADR-003

## Target area

- `tests/unit/walkers/quant/`

## Acceptance criteria

- Two identical invocations of `summarize_change` over the same success scenario produce field-for-field equal `QuantInterpretation` outputs.
- The replay suite covers service results for `OK`, `DEGRADED` and `MISSING_COMPARE`, and a constructed upstream profile for `MISSING_HISTORY`. The test states that this last case is not a fixture replay.
- The replay suite covers `INSUFFICIENT_HISTORY` on both volatility fields, and on `volatility_change_flag` alone.
- `walker_version` is equal across repeated invocations for every tested scenario.
- No new fixture files or fixture-index extensions are introduced.
- No inference-rule behavior changes are mixed into this WI.
- No telemetry assertions are duplicated here.

## Test intent

- For each selected fixture-backed scenario, build or load the fixture index once, call `summarize_change` twice with identical inputs, and compare the two `QuantInterpretation` outputs with `==`.
- Keep scenario selection narrow and explicit so reviewers can see which upstream statuses and insufficient-history branches are locked by replay coverage.
- Use the public entry point only; do not test private helpers.
- Use the default risk fixtures or test-local packs. Do not import scripts.daily_var_fixtures.
- `MISSING_COMPARE`, and so `COMPARE_POINT_MISSING`, comes from the first calendar date. For the default request, a missing observation on an existing prior date gives `DEGRADED`.
- From the service, an insufficient regime always comes with an insufficient change flag, because both need 20 valid points. The flag alone is insufficient when at least 20 points are valid but fewer than five of the last ten dates are. Those gaps make the profile `DEGRADED`.

## Candidate implementation

Reference only: commit ab223ab on codex/daily-var-attribution (3dc2e89), one test file of 59 lines.

- **Reuse:** the paired calls, the equality, JSON and version assertions, and the patched `MISSING_HISTORY` case.
- **Change:** replace `build_case`, `RATES` and `MEASURE` from scripts.daily_var_fixtures with test-local packs, and add the case where only the change flag is insufficient.

## Review focus

- Replay equality is asserted at the public walker boundary, not only at helper level.
- Scenario coverage matches the PRD status surface, and the constructed case is labelled as such.
- This WI stays test-only and does not reopen implementation scope.

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. The PRD-4.2-v2 changes, WI-4.2.5 and WI-4.2.6 merged first.
2. **Scope clarity** - Replay tests only; no behavior or telemetry changes.
3. **Dependency clarity** - WI-4.2.5 and WI-4.2.6 are done (PR #225 and PR #226).
4. **Target location** - Replay test file under `tests/unit/walkers/quant/` is explicit.
5. **Acceptance clarity** - Repeated-invocation equality cases and required status coverage are concrete.
6. **Test clarity** - Replay-style equality assertions and the source of each status are explicit.
7. **Evidence / replay** - This WI directly verifies the PRD replay invariant at the walker boundary.
8. **Decision closure** - No unresolved replay-design question remains; the PRD already defines the invariant and coverage intent.
9. **Shared infra** - No shared-infra behavior changes occur in this slice.

## Residual notes for PM / downstream

- This slice closed the remaining replay evidence gap. The public v2 implementation and telemetry are on `main`.
- Keep any future fixture-gap follow-up separate if an unreachable PRD branch is discovered during coding.
