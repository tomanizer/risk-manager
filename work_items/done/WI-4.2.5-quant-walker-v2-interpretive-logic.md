# WI-4.2.5

## Status

**DONE** - Merged to `main` on 2026-12-27: the handoff contract in [PR #216](https://github.com/tomanizer/risk-manager/pull/216), the percentage rule in [PR #217](https://github.com/tomanizer/risk-manager/pull/217) and the implementation in [PR #225](https://github.com/tomanizer/risk-manager/pull/225). The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. PR #217 has two exceptions. The agent review passed at 5a69c76. The final commit b16eb42, a merge of `main`, had CI and Codex checks but no separate agent review. The Codex review of that commit completed about one minute after PR #217 merged, also with no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** on a stack. On 2026-12-25 the repository owner approved building this item on reviewed but unmerged code and specs. That is not approval to merge the result. The typed-contract prerequisite, WI-4.2.4, is done (PR #193).

- None for coding.
- The handoff contract (5c40a8e) and the percentage rule (5e4a5d2) both passed independent review but are not on `main`. They merge before this code.

### Settled: percentage cutoffs

The repository owner decided on 2026-12-25 that:

- the percentage test always applies alongside the standard-deviation test, and either one is enough
- a move of exactly 5% or 20% in decimal reaches the cutoff, even when its recorded binary fraction falls slightly below it

PRD-4.2-v2 defines the rule under "Percentage cutoffs": `abs(delta_pct) >= cutoff - 5e-16`. In these examples `rolling_std` is 25 and the volatility regime is not `HIGH`, so only the percentage test can pass:

| Prior to current | Recorded `delta_pct` | `significance` |
| --- | --- | --- |
| 100 to 106 | `0.06` | `MODERATE` |
| 100.2 to 105.21 | `0.049999999999999906` | `MODERATE` |
| 100.2 to 95.19 | `-0.05000000000000005` | `MODERATE` |
| 100.2 to 120.24 | `0.19999999999999993` | `HIGH` |
| 100.2 to 80.16 | `-0.20000000000000007` | `HIGH` |

The PRD table also has four moves just short of a cutoff. They stay at the lower level.

## Linked PRD

`docs/prds/phase-2/PRD-4.2-quant-walker-v2.md`

Governing sections: "Classification vocabularies and inference rules", including "Percentage cutoffs"; "Interpretation consistency at handoff"; and the patterns for percentage and handoff tests under "Test intent".

Implementation on `main` before this item: `src/walkers/quant/walker.py` delegated to the upstream service and returned `RiskChangeProfile | ServiceError`. Upstream service semantics: [`docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`](docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md).

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/adoption_matrix.md`

## Purpose

Implement the Quant Walker v2 interpretive behavior: widen `summarize_change` to return `QuantInterpretation | ServiceError`, preserve upstream propagation rules, and encode every PRD-defined inference rule in a single focused behavior slice without mixing telemetry adoption. Deliver the walker's own check that an interpretation agrees with the profile it carries.

## Scope

- Update `src/walkers/quant/walker.py` so `summarize_change`:
  - still delegates to `get_risk_change_profile` first
  - returns the upstream `ServiceError` unchanged on error paths
  - raises the same `ValueError` as the upstream service on request-validation paths
  - constructs `QuantInterpretation` on successful upstream `RiskChangeProfile` results
- Implement deterministic inference for:
  - `change_kind`
  - `significance`
  - `confidence`
  - `caveats`
  - `investigation_hints`
  - `walker_version`
- Add `QuantInterpretation.validate_for_handoff(self) -> None` in `src/walkers/quant/contracts.py`, per "Interpretation consistency at handoff".
- Use one implementation of the inference rules for `summarize_change` and the method.
- Update package exports only as needed for the widened public surface.
- Add or update unit tests covering the reachable inference-rule matrix and the v2 contract migration of the existing parity tests.

## Out of scope

- `emit_operation` telemetry wiring
- `docs/shared_infra/adoption_matrix.md` updates
- Replay-focused two-invocation equality suite
- New fixtures, new upstream service statuses, or any change to `risk_analytics` semantics
- Orchestrator wiring or PRD-5.1-v2 implementation
- Any change to `QuantInterpretation` fields, vocabularies, construction behavior or `QUANT_WALKER_VERSION`, which stays `v2.0.0`
- Checking or recalculating the profile's own figures, which WI-1.1.13 owns
- Any cutoff or tolerance other than those in "Percentage cutoffs", and any tolerance on the standard-deviation test

## Dependencies

Merged prerequisites:

- WI-4.2.4-quant-walker-v2-typed-contracts (PR #193)
- WI-4.2.3-quant-walker-v2-implementation-prd
- WI-4.2.2-quant-walker-delegate-slice
- PRD-1.1-v2 implementation already stable on `main`

Not dependencies: WI-1.1.12, WI-1.1.13 and WI-5.1.5.

Canon (not WI-gated):

- ADR-001
- ADR-002
- ADR-003

## Target area

- `src/walkers/quant/walker.py`
- `src/walkers/quant/contracts.py`, for `validate_for_handoff()` only
- `src/walkers/quant/__init__.py`, only if exports must change
- `tests/unit/walkers/quant/`
- `tests/unit/walkers/quant/test_summarize_change_parity.py`

## Acceptance criteria

- `summarize_change` is still importable as `from src.walkers.quant import summarize_change`.
- On successful upstream calls, `summarize_change` returns `QuantInterpretation` and preserves the upstream object verbatim in `.risk_change_profile`.
- On upstream `ServiceError` results, `summarize_change` returns the same `ServiceError` unchanged.
- On request-validation failures, `summarize_change` raises the same `ValueError` message the upstream service raises.
- The public return type annotation is exactly `QuantInterpretation | ServiceError`.
- `change_kind`, `significance`, `confidence`, `caveats`, and `investigation_hints` are computed exactly per PRD-4.2-v2 inference rules using only typed upstream fields.
- A move is material, or high, when either the standard-deviation test or the percentage test passes, including when `rolling_std` is positive.
- Every row in the PRD's "Percentage cutoffs" tables gives the stated result, and `delta_pct` is returned unchanged.
- `caveats` and `investigation_hints` are deduplicated and returned in lexicographic ascending order.
- No private `risk_analytics` internals are imported.
- Unit tests cover every rule branch for all five interpretive outputs, using existing fixtures or test-local profiles and packs.
- Tests cover `OK`, `DEGRADED` and `MISSING_COMPARE` profiles returned by the service, and a directly constructed `MISSING_HISTORY` profile.

Handoff check:

- `validate_for_handoff()` takes no arguments and returns `None` for every interpretation returned by `summarize_change` over a profile whose numbers are finite, directly and after `model_validate_json`. The reloaded object equals the original.
- It raises `ValueError` for any disagreement in `change_kind`, `significance`, `confidence`, the complete ordered `caveats`, the complete ordered `investigation_hints`, or `walker_version` against the current `QUANT_WALKER_VERSION`.
- It raises `ValueError` for an undeclared attribute on the interpretation or on any model nested in it. Model equality ignores these, so equality alone does not meet this criterion.
- It repairs, sorts and changes nothing. It calls no service or walker entry point and emits no event.
- Thresholds, the percentage tolerance, precedence and vocabulary mappings exist once in the package.
- An inconsistent interpretation can still be constructed.

## Test intent

- Use table-driven tests that map each reachable fixture-backed scenario to the expected `ChangeKind`, `SignificanceLevel`, `ConfidenceLevel`, `QuantCaveatCode` tuple, and `InvestigationHint` tuple.
- Retain explicit service-error and `ValueError` propagation assertions so the v2 widening does not regress v1 error semantics.
- Keep the test matrix reviewable: each row should be traceable back to a named PRD rule clause.
- Build test-local `RiskChangeProfile` objects or in-memory packs, or use the risk fixtures on `main`. Do not import scripts.daily_var_fixtures, which belongs to WI-5.1.5.

### Status reachability

| Status | Source in tests |
| --- | --- |
| `OK` | Service. The default pack has at most six dates, so both volatility fields are `INSUFFICIENT_HISTORY`. Use a longer test-local pack or a constructed profile for `HIGH` confidence. |
| `DEGRADED` | Service |
| `MISSING_COMPARE` | Service, on the first calendar date (2026-01-02 in the default pack). For the default request, a missing observation on an existing prior date is also a gap in the window. The status is then `DEGRADED`, and the caveat is `PROFILE_DEGRADED` and not `COMPARE_POINT_MISSING`. Test both cases. |
| `MISSING_HISTORY` | Constructed profile only. The service cannot currently return it, because the current observation exists. |

Also cover `INSUFFICIENT_HISTORY` on each volatility field alone, `previous_value` of null and of zero, and all three service errors.

### Percentage tests

Use a `rolling_std` too large for the standard-deviation test to pass and a volatility regime other than `HIGH`. Cover all nine example rows in the PRD and these exact boundary values, each with both signs:

| Cutoff | Lowest `abs(delta_pct)` that passes | Next lower value, which fails |
| --- | --- | --- |
| `0.05` | `0.0499999999999995` | `0.049999999999999496` |
| `0.20` | `0.1999999999999995` | `0.19999999999999948` |

Set `delta_pct` explicitly for the boundary values, on a profile with matching levels such as 100 to 105. The profile contract accepts a supplied percentage within its own tolerance.

Also cover:

- a move that passes only the standard-deviation test, at both levels
- a null `delta_pct` from a zero prior, where the standard-deviation test still applies
- `abs(delta_abs)` exactly at 1.0 and 2.0 times `rolling_std`, which passes, and the next lower binary64 value, which fails

### Handoff tests

1. Acceptance, live and reloaded from JSON, for each status in the table above.
2. Rejection of a change to each of `change_kind`, `significance`, `confidence` and `walker_version`.
3. Rejection of a missing, extra, repeated and reordered code, in `caveats` and separately in `investigation_hints`.
4. Rejection of an undeclared attribute such as `cause`, added with `model_copy(update=...)` to the interpretation, to its profile and to the profile's `node_ref`.
5. Acceptance, live and reloaded, of the results in the PRD's "Percentage cutoffs" tables, and rejection when `significance` is changed to the level on the other side of the cutoff.
6. A `DEGRADED` profile and its interpretation rewritten together as `OK`. This passes, and the test records the limit in "What the check does not prove".
7. No service call, walker entry-point call or `operation` event during the check, and the object is unchanged. Capture events through the shared logger, because this slice has no `emit_operation` in the walker to patch. The same test must pass in WI-4.2.6.

## Candidate implementation

Reference only: branch codex/daily-var-attribution at 3dc2e89. Unmerged candidate code is not an accepted contract.

| Commit | Content | Reuse |
| --- | --- | --- |
| 5b162f8 | Rules in `walker.py`, interpretation tests, migrated parity test | Reuse the rules and the parity test. Change the tests as below. |
| 8645447 | `5e-16` percentage tolerance and its test | Reuse. It matches the PRD rule and value. Its test lacks the exact boundary values and the 100 to 106 example. |
| 87093be | `validate_for_handoff()` in `contracts.py` and its tests | Reuse the shared-rule structure. The method is incomplete. |

Take the walker from 5b162f8 and apply only the tolerance change from 8645447. The walker file in 8645447, 87093be and the final candidate also contains the WI-4.2.6 telemetry.

Changes needed:

1. Extend the tolerance test with the exact boundary values and the missing cases in "Percentage tests".
2. Reject undeclared attributes. A probe at 3dc2e89 added `cause` to the interpretation, its profile and the profile's `node_ref`. The method accepted all three.
3. Replace every use of scripts.daily_var_fixtures in the interpretation tests with test-local data.
4. Extend the handoff tests. The candidate tests one or two changed values per field. It lacks JSON reload, missing caveats, extra hints, repeated and reordered codes, `walker_version`, undeclared attributes and the consistent rewrite.
5. Capture events through the shared logger. The candidate patches `emit_operation` in the walker, which does not exist until WI-4.2.6.

## Review focus

- Rule fidelity to PRD-4.2-v2 without hidden thresholds or new semantics, including the comparison form and `5e-16` tolerance in "Percentage cutoffs"
- Preservation of upstream error propagation and request-validation behavior
- One implementation of the rules, with undeclared attributes rejected at every nesting level
- No claim that the check proves authenticity, cause or correct figures
- Narrow slice discipline: interpretive logic and its handoff check only, no telemetry or adoption-matrix work mixed in

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. 5c40a8e and 5e4a5d2 merged first, in PR #216 and PR #217.
2. **Scope clarity** - Met. Interpretive logic, the handoff check and their tests; telemetry remains out of scope.
3. **Dependency clarity** - Met. Work-item dependencies are done and the specs are merged.
4. **Target location** - Met.
5. **Acceptance clarity** - Met. The percentage rule has exact boundary values.
6. **Test clarity** - Met. Rule, percentage and handoff tests are listed.
7. **Evidence / replay** - Met. Upstream replay metadata remains nested on `risk_change_profile`; no parallel evidence surface is introduced.
8. **Decision closure** - Met for methodology. The owner settled the percentage rule on 2026-12-25 and the PRD states one reading. The stack approval is in the record above.
9. **Shared infra** - Met. Shared infra canon is linked; telemetry adoption is deferred to WI-4.2.6.

## Residual notes for PM / downstream

- This is the gating implementation slice for PRD-5.1-v2 coding work because it makes the typed Quant Walker output exist on `main`.
- Keep telemetry adoption separated so review can focus on inference correctness first.
- WI-5.1.6 consumes `validate_for_handoff()` after WI-4.2.7.
