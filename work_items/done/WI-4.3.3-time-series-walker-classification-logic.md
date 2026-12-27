# WI-4.3.3

## Status

**DONE** - Merged to `main` on 2026-12-27: the handoff contract in [PR #216](https://github.com/tomanizer/risk-manager/pull/216) and the implementation in [PR #218](https://github.com/tomanizer/risk-manager/pull/218). WI-4.3.2 merged first, in PR #211. The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. For PR #218, the agent review passed at c40505d. The next commit, 1bee298, changed only one dependency line in this work item. The final commit ac76e46, a merge of `main`, had CI and Codex checks but no separate agent review. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** on a stack. On 2026-12-25 the repository owner explicitly approved building this item on its reviewed, unmerged specs. The branch also carries the reviewed, unmerged WI-4.3.2 code at `3e9711d`. Merge order is unchanged: WI-4.3.2 and spec `5c40a8e` first, then this code.

### Blockers before this item was started

| Blocker | Owner | What clears it |
| --- | --- | --- |
| WI-4.3.2 is not merged | Coding Agent, Review Agent, then human | WI-4.3.2 merges on `main` |
| The handoff contract in PRD-4.3 (5c40a8e) passed independent review but is not on `main` | Human | A human merges it, or explicitly approves stacking this work on it |

A PM or agent review does not clear the human blocker. PM moves this slice to `ready/` after both are cleared.

## Linked PRD

`docs/prds/phase-2/PRD-4.3-time-series-walker-v1.md`

Governing sections: "Classification vocabularies and inference rules", "Assessment consistency at handoff", and "Handoff tests" under "Test intent". The ownership table is in PRD-4.2-v2, "Interpretation consistency at handoff".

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

Implement the Time Series Walker v1 entry point and deterministic classification logic over `RiskChangeProfile`, returning `TimeSeriesAssessment | ServiceError` per PRD-4.3 while preserving upstream service semantics. Deliver the walker's own check that an assessment agrees with the profile it carries.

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
- Add `TimeSeriesAssessment.validate_for_handoff(self) -> None` in the contracts module, per "Assessment consistency at handoff".
- Use one implementation of the rules for `assess_time_series` and the method.
- Enforce the finite-score rule: when the score inputs are available but the binary64 result is not finite, `assess_time_series` raises `ValueError` and returns no assessment.
- Keep `WALKER_VERSION` exported from `src.walkers.time_series` with the value `time_series-v1.0.0`.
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
- New fields, vocabulary members, thresholds or construction checks on labels, confidence or caveats
- Checking or recalculating the profile's own figures, which WI-1.1.13 owns

## Dependencies

Blocking:

- WI-4.3.2-time-series-walker-typed-contracts

Merged prerequisites:

- WI-4.3.1-time-series-walker-v1-implementation-prd

Not dependencies: WI-1.1.12, WI-1.1.13, WI-5.1.5 and the Quant Walker items.

Canon:

- PRD-4.3
- PRD-1.1-v2
- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Target area

- `src/walkers/time_series/walker.py` <!-- drift-ignore -->
- `src/walkers/time_series/contracts.py` for `validate_for_handoff()` and the finite-score rule, and otherwise only for narrow validation corrections if tests reveal a contract bug <!-- drift-ignore -->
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

Handoff check:

- `validate_for_handoff()` takes no arguments and returns `None` for every assessment returned by `assess_time_series`, directly and after `model_validate_json`. The reloaded object equals the original.
- It raises `ValueError` for any disagreement in the score, the four classifications, the complete ordered `caveat_codes`, any of the eight mirrored fields, or `walker_version` against the current `WALKER_VERSION`.
- The score comparison is exact in binary64. A null equals only null, and positive and negative zero are equal.
- It raises `ValueError` for an undeclared attribute on the assessment or on any model nested in it. Model equality ignores these, so equality alone does not meet this criterion.
- It repairs, sorts and changes nothing. It calls no service or walker entry point and emits no event.
- A non-finite score raises `ValueError` from `assess_time_series`. It is never returned, serialized or replaced with null or a bound.
- Thresholds, precedence and vocabulary mappings exist once in the package.
- An assessment with inconsistent labels, confidence or caveats can still be constructed.
- `WALKER_VERSION` is importable from `src.walkers.time_series` and unchanged.

## Test intent

- Mock or fixture-drive `get_risk_change_profile` to assert one-call delegation and error pass-through.
- Add classification truth-table tests for trend, outlier, regime-change, volatility direction, confidence, and caveat-code rules.
- Add parity tests proving unchanged upstream error behavior.
- Add replay-determinism tests proving repeated invocation over identical fixture context yields equal output.
- Add import hygiene checks if the repository has an established pattern for walker import boundaries.
- Build test-local `RiskChangeProfile` objects or in-memory packs, or use the risk fixtures on `main`. Do not import scripts.daily_var_fixtures, which belongs to WI-5.1.5.
- Include all four `ValueError` pass-through cases in "Error handling", including an explicit `compare_to_date` that is not a business day.

### Status reachability

- `OK`, `DEGRADED` and `MISSING_COMPARE` come from the service. The default pack has at most six dates, so use a longer test-local pack or a constructed profile for `MEDIUM` and `HIGH` confidence.
- `MISSING_COMPARE`, and so `MISSING_COMPARE_POINT`, comes from the first calendar date (2026-01-02 in the default pack). For the default request, a missing observation on an existing prior date is also a gap in the window. The status is then `DEGRADED` and the caveat is `DEGRADED_UPSTREAM`. Test both cases.
- `MISSING_HISTORY` needs a constructed profile. The service cannot currently return it, because the current observation exists.

### Handoff tests

1. Acceptance, live and reloaded from JSON, for `OK`, `DEGRADED` and `MISSING_COMPARE` from the service and for a constructed `MISSING_HISTORY` profile.
2. Rejection of a change to each interpretive field, to `walker_version`, and to each mirrored field through an unchecked copy.
3. Rejection of a null score where one is computable, a populated score where none is, and a score that differs in its last binary64 digit.
4. Rejection of a missing, extra, repeated and reordered caveat code, including each code required by a zero-variance baseline.
5. Rejection of an undeclared attribute such as `cause`, added with `model_copy(update=...)` to the assessment, to its own `node_ref`, to its profile and to the profile's `node_ref`.
6. A finite profile whose score overflows, for example a level of `1.7e308`, a mean of `-1.6e308` and a standard deviation of `5e307`. `assess_time_series` raises `ValueError` and emits no `assess_time_series` event.
7. A `DEGRADED` profile and its assessment rewritten together as `OK`. This passes, and the test records the limit in "Ownership and limits".
8. No service call, walker entry-point call or `operation` event during the check, and the object is unchanged. Capture events through the shared logger, because this slice has no `emit_operation` in the walker to patch. Tests 6 and 8 must also pass in WI-4.3.4.

## Candidate implementation

Reference only: branch codex/daily-var-attribution at 3dc2e89. Unmerged candidate code is not an accepted contract.

| Commit | Content | Reuse |
| --- | --- | --- |
| a25f488 | Rules in `walker.py`, classification tests, pinned-profile replay test | Reuse the rules and the truth tables. Change the test data as below. |
| bc4b04e | `validate_for_handoff()` in `contracts.py` and its tests | Reuse the shared-rule structure. The method is incomplete. |
| d02c3c2 | `allow_inf_nan=False` on `current_z_score` | Take that constraint here. It makes the overflow example raise `ValueError` before any event. |

Take the walker from a25f488 and not from the final file, which also contains the WI-4.3.4 telemetry.

Changes needed:

1. Reject undeclared attributes. A probe at 3dc2e89 added `cause` to the assessment, its `node_ref`, its profile and the profile's `node_ref`. The method accepted all four.
2. Replace every use of scripts.daily_var_fixtures in the classification tests with test-local data.
3. Extend the handoff tests. The candidate lacks JSON reload by status, `walker_version`, unchecked mirrored fields, a last-digit score change, a populated score where none is computable, repeated and reordered codes, undeclared attributes, overflow and the consistent rewrite.
4. Capture events through the shared logger. The candidate patches `emit_operation` in the walker, which does not exist until WI-4.3.4.
5. Leave out the constructor check on caveat order, as WI-4.3.2 states.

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
- One implementation of the rules, with undeclared attributes rejected at every nesting level
- No claim that the check proves authenticity, cause or correct figures

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - PRD-4.3 is linked. Met. The handoff contract merged first, in PR #216.
2. **Scope clarity** - Entry-point behavior, classification and the handoff check only; no telemetry.
3. **Dependency clarity** - WI-4.3.2 is done (PR #211).
4. **Target location** - Time Series Walker package and tests are explicit.
5. **Acceptance clarity** - Classification, delegation, error, replay and handoff criteria are concrete.
6. **Test clarity** - Truth-table, parity, replay and handoff tests are explicit.
7. **Evidence / replay** - Replay-determinism expectations are explicit.
8. **Decision closure** - PRD-4.3 closes all v1 inference decisions.
9. **Shared infra** - Telemetry shared-infra adoption is deferred to WI-4.3.4.
