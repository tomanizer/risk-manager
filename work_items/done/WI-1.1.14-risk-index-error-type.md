# WI-1.1.14

## Status

**DONE** - Merged to `main` on 2026-12-27 as MERGE_SHA_231: the risk index fix and its tests in [PR #231](https://github.com/tomanizer/risk-manager/pull/231). Before the merge, an independent agent review passed and CI passed. The agent review is model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time.

**IN PROGRESS** - Corrects a defect against the merged PRD-1.1-v2 contract. It is a prerequisite of WI-5.1.7 and not of WI-5.1.6.

- None.

## Linked PRD

`docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md`

Governing sections:

- "Index construction": building a `FixtureIndex` revalidates the complete pack, including rows altered through unchecked model copies
- "Validation error channel": a failure of these rules raises `ValueError`
- "Case: invalid source pack": `ValueError` when the `FixtureIndex` is built

## Linked ADRs

- ADR-001
- ADR-002

## Linked shared infra

- `docs/shared_infra/index.md`

Impact: none. No telemetry, shared code or adoption change.

## Purpose

Make the risk `FixtureIndex` raise `ValueError` for every invalid container of snapshots or rows, as its contract requires.

At df99832 it raises `TypeError` ("unhashable type") when an unchecked copy of the pack holds a set or frozenset in place of a tuple of snapshots or rows. The dump that precedes validation fails before validation starts. The pack is rejected, but callers that rely on the contract see the wrong exception.

## Scope

- In `FixtureIndex.__init__`, turn the `TypeError` from dumping an invalid container into a `ValueError`, and keep the original error as its cause.
- Follow the guard in `src/modules/controls_integrity/fixtures/loader.py`. It covers only the dump.
- Add regression tests.

## Out of scope

- Any other change to intake rules, calculations, statuses, signatures or exports
- Any change to a fixture file, schema, pack digest, `data_version` or `service_version`
- The controls loader, or a helper shared by both loaders
- Orchestrator or walker code
- A PRD change

## Dependencies

- WI-1.1.12-risk-observation-validation

## Target area

- `src/modules/risk_analytics/fixtures/loader.py`
- `tests/unit/modules/risk_analytics/test_point_quality.py`

## Acceptance criteria

- Building an index raises `ValueError` when an unchecked pack copy holds a set or a frozenset of snapshots.
- It raises `ValueError` when an unchecked snapshot copy holds a set or a frozenset of rows.
- The original `TypeError` is available as `__cause__`.
- Only the dump is guarded. A `TypeError` raised elsewhere in index construction is not converted.
- Faults that already raised `ValueError` still do.
- A valid pack builds an index whose pack equals the original and has the same digest.
- Existing tests are unchanged and pass, including the pinned digests in `tests/unit/scripts/test_daily_var_fixtures.py`.

## Test intent

Unit tests in test_point_quality.py, beside the existing index rechecks:

- `test_index_rejects_unordered_containers`: set and frozenset, each for snapshots and for rows. Check `ValueError` and its cause. All four cases must fail before the change.
- `test_index_accepts_a_valid_pack_unchanged`: equal pack and equal canonical JSON digest before and after building

Run the existing risk analytics, fixture, walker and orchestrator tests as a regression check.

## Evidence and replay expectations

- The pinned pack and its digest do not change, so existing replays are unaffected.
- An invalid pack still produces no index, lookup, output or `ServiceError`.

## Stop conditions

- The fix would change which packs are accepted.
- The fix needs a change to a contract, fixture or shared module.

## Review focus

- The guard is no wider than the dump
- The tests fail without the change
- No change for valid packs

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-1.1-v2 is on `main` and names the exception.
2. **Scope clarity** - Met. One guard and its tests.
3. **Dependency clarity** - Met. WI-1.1.12 is merged (PR #212 and PR #213).
4. **Target location** - Met.
5. **Acceptance clarity** - Met.
6. **Test clarity** - Met. Unit tests are named.
7. **Evidence / replay** - Met. Digests do not change.
8. **Decision closure** - Met. No open decision or ADR.
9. **Shared infra** - Met. No impact.
