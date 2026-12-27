# WI-5.1.5

## Status

**DONE** - Merged to `main` on 2026-12-27: PRD-5.1-v2 in [PR #221](https://github.com/tomanizer/risk-manager/pull/221) and the implementation in [PR #222](https://github.com/tomanizer/risk-manager/pull/222). The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS** - PRD-5.1-v2 (spec commit 7ec2a47) passed independent contract review and awaits a human merge to `main`. Coding started on a local stack before any human approval. On 2026-12-25 the repository owner explicitly approved building this item on its reviewed, unmerged specs. The spec must still merge before this code, or ahead of it in the same stack.

- None in the slice itself.
- Dispatch gate: the human merge or stack decision for PRD-5.1-v2 and its registry sync. **Owner:** Human. If any fixture value, name or digest changes before then, return this item to the Issue Planner before coding.

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md`

Governing sections: "Synthetic fixtures (WI-5.1.5)", the canonical JSON definition in "Run identity", and the WI-5.1.5 list in "Acceptance criteria". If this item and the PRD differ, the PRD governs and the difference is a stop condition.

Upstream service semantics: `docs/prds/phase-1/PRD-1.1-risk-summary-service-v2.md` and PRD-2.1.

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`

Uses the existing shared `EvidenceRef`. No shared infrastructure changes, no telemetry and no adoption-matrix update.

## Purpose

Provide matched synthetic risk and control packs for one desk over 60 business dates, so that reviewers and later orchestrator work can test a daily VaR move against known, reproducible evidence.

## Scope

- One builder module with exactly the PRD's public names: `CALENDAR`, `MEASURE`, `RATES`, `MISSING_BOOK`, `CASE_LABELS`, `build_case` and `DailyVarCase`.
- Ten cases built in memory from six risk packs and three control packs, using the existing pack models.
- One added section in `fixtures/README.md` covering the calendar, units, cases and replay inputs.
- Unit tests that prove every pinned digest and every expected service result.

## Dependencies

All of these are in `work_items/done/`:

- WI-1.1.3-risk-summary-history-service
- WI-1.1.7-risk-change-profile-and-replay
- WI-2.1.3-integrity-assessment-service
- WI-2.1.4-controls-integrity-replay-and-validation
- WI-2.1.6-shared-evidence-ref-extraction

## Not dependencies

WI-1.1.12 and WI-2.1.7 are not prerequisites, although the earlier candidate version of this item listed them. The PRD states that their stricter input rules are not requirements here. This was checked by applying the candidate commit to the spec commit without either item: it imports only contracts on `main`, its tests pass, and all nine digests match. WI-1.1.13 and the Quant and Time Series Walkers are also not needed.

## Target area

Exact write area. No other file may change.

- `fixtures/README.md` (add one section, leave the existing text unchanged)
- `scripts/daily_var_fixtures.py` (new) <!-- drift-ignore -->
- `tests/unit/scripts/test_daily_var_fixtures.py` (new) <!-- drift-ignore -->

Component boundary: `fixtures/`, `tests/` and a script. Nothing under `src/`.

## Out of scope

- The v2 entry point, result contract, run ID, routing or saved-result validation (WI-5.1.6)
- Changing existing fixture packs, schemas, default indexes, services, walkers or v1 orchestration
- Writing pack files to disk, live data or a firm calendar
- Storing calculated statistics or classifications in the packs or builder
- Extra cases such as short calendars, constant series, zero priors or control warnings
- Stricter input validation from WI-1.1.12 or WI-2.1.7
- Dashboard, report, attribution or command-line work

## Existing implementation to reuse

Commit df9e395 on the local branch codex/daily-var-attribution already implements this slice: 276 added lines in the three files above. Bring it over with `git cherry-pick -x df9e395`, then close the gaps below in a follow-up commit. Do not rewrite the builder.

Planner check against the PRD, run on an export of the spec commit with df9e395 applied:

| PRD rule | df9e395 |
| --- | --- |
| Public names, signature, default case, `ValueError` on an unknown key | Meets |
| `DailyVarCase` fields, fixed date and measure, new indexes on each call | Meets |
| Calendar, `calendar_basis`, both target nodes, both observation series | Meets |
| Case keys, labels, order, pack pairing, targets, snapshot and `supersedes` | Meets |
| Six risk and three control digests | All nine match |
| Schema validation and JSON round trip for every case | Meets, but tests cover three cases for schemas and none for round trip |
| Expected service results | All values, statuses, reasons and codes match, but tests assert only some |
| No random source, clock, environment, default fixture or network | Meets, not tested |
| README covers calendar, units, cases and replay inputs | Partly, see gap 1 |

Gaps to close:

1. **README.** The replay sentence tells the reader to keep the "full v2 result with its input manifest", which does not exist until WI-5.1.6. Replace it with the PRD rule: a pack is identified by `data_version`, `service_version` and SHA-256 digest, and a snapshot ID alone does not identify content. Also state that the `demo-gbp-millions-` prefix records the unit, that no conversion is performed, and that `supersedes` holds a case key and not a run ID.
2. **Tests.** Add the tests listed under "Test intent". No builder change is expected.

## Acceptance criteria

Contract:

- The public names, fields, calendar, targets, observations and labels match the PRD exactly. `CASE_LABELS` is in the PRD's case order.
- The builder imports only from the standard library, `src.modules.controls_integrity`, `src.modules.risk_analytics` and `src.shared`.
- Every pack matches its pinned digest, in the same process and in a new one:

| `data_version` | SHA-256 |
| --- | --- |
| `demo-gbp-millions-jump-v1` | `93572059b962cc470c16613d750d66bf5da07138e08b1a320816b98651cd157c` |
| `demo-gbp-millions-flat-v1` | `02cbc67ee863bf13275eeb63f3277ecaa813d561ef84446b1922accbb76cd7b5` |
| `demo-gbp-millions-unstable-v1` | `e24fe32a8c605a72ac17ea934a0bcba3a3804b4ca3ce6947292017712e85a90a` |
| `demo-gbp-millions-revision-v1` | `b31e3c95afd47259ea509cb5b78beb22b332236b69f68efaa9ad31fc41d47522` |
| `demo-gbp-millions-revision-v2` | `c3b2fff1f0b241a839d9f1470ccb87887a93194060986c87fe777ed69dcdd912` |
| `demo-gbp-millions-gap-v1` | `52c022e9e8d20abb3d84e02ed27f239339cf604cb4540bf84c2ad9dcd63373b8` |
| `demo-controls-clean-v1` | `ddb727e61eb1ec6b5be10028a9eaf180adcaf6f3d3536fb68dbb5e7d64cf53e3` |
| `demo-controls-failed-v1` | `94c1ed149cb82c0c54acab8d0dc8b8611b8eb84f79e3f446ffe82a697b77b0f3` |
| `demo-controls-gap-v1` | `53fc3affb2aa12d5545f0146fb1d6cceda38cdf5a47426fca400c63da3c77462` |

- Both packs of all ten cases validate against their existing JSON schemas and reload from JSON as equal packs.
- `jump` and `failed` have equal risk packs, as do `flat` and `flat-failed`. The clean and failed control packs differ only in `data_version` and the 2026-03-27 `RECONCILIATION` row.
- `degraded-prior` and `corrected` use the same snapshot IDs but have different `data_version` values and digests.

Service results for every case, checked through `get_risk_change_profile`, `get_risk_history` over the full calendar and `get_integrity_assessment`:

| Case | Required result |
| --- | --- |
| `jump` | Jump profile row, `OK`. History `OK`, 60 points. Controls `TRUSTED`. |
| `flat` | Flat profile row, `OK`. History `OK`, 60 points. Controls `TRUSTED`. |
| `unstable` | Unstable profile row, `OK`. History `OK`, 60 points. Controls `TRUSTED`. |
| `failed` | Same risk results as `jump`. Controls `BLOCKED` on `RECONCILIATION_FAIL`, with the evidence reference retained on the fourth check. |
| `flat-failed` | Same risk results as `flat`. Same control result as `failed`. |
| `degraded-prior` | Provisional profile row, `DEGRADED`, 59 points and both ordered reasons. History `DEGRADED`, 60 points and its reason. Controls `TRUSTED`. |
| `corrected` | Revised profile row, `OK`. History `OK`, 60 points. Controls `TRUSTED`. `supersedes` is `degraded-prior`. |
| `history-gap` | Gap profile row, `DEGRADED`, 57 points and its reason. History `PARTIAL`, 57 points and its reason. Controls `TRUSTED`. |
| `missing-book` | `RATES` as `jump`. `MISSING_BOOK` returns a `MISSING_NODE` service error from the profile and the assessment. |
| `blocked` | The profile and the assessment return a `MISSING_SNAPSHOT` service error. |

- Each profile row means every column of the PRD's "Expected service results" table: prior, current, both deltas, points, mean, sample standard deviation, minimum, maximum, regime, change flag and status. Compare decimals with an absolute tolerance of `1e-6`.
- Every returned assessment has assessment status `OK` and no cautionary codes. Every `TRUSTED` result also has no blocking codes.
- `get_risk_history` reports a missing node or snapshot as a `RiskHistorySeries` status and not as a service error. That is existing PRD-1.1-v2 behaviour and must not change.

Isolation:

- Existing fixture packs, schemas, everything under `src/` and all v1 results are unchanged.

## Test intent

Unit tests only. Keep the 16 tests from df9e395 and add:

1. **Digests:** a literal map of the nine pinned digests, copied from the PRD. Hash each pack with the PRD's canonical JSON and check every case's two packs. Assert that all nine versions were seen.
2. **New process:** build every case in a subprocess with a different `PYTHONHASHSEED` and compare pack JSON bytes with the current process.
3. **Contract:** exact `CASE_LABELS` items in order, both complete `NodeRef` values, and each case's targets, snapshot, date, measure and `supersedes`. Assert that `DailyVarCase` is frozen and that two calls return distinct index objects.
4. **Schemas and round trip:** extend the schema test to all ten cases and assert that each reloaded pack equals the original.
5. **Profiles:** one parameterized test over the five rows of the expected-results table, checking every column and the exact `status_reasons` tuple.
6. **History:** status, point count and exact reasons for every risk pack, including `degraded-prior` and `history-gap`.
7. **Controls:** trust state, assessment status, blocking and cautionary codes for every returned assessment. For both failed cases, assert the complete evidence reference: type, ID, source date and snapshot ID.
8. **Typed errors:** `missing-book` and `blocked` exactly as in the acceptance table.
9. **Matched packs:** the clean and failed packs are equal after replacing `data_version` and the one reconciliation row. `degraded-prior` and `corrected` differ in version and digest.
10. **Isolation:** the builder still works when both default pack loaders are patched to raise, and its imports stay within the allowed list.

**Compatibility test point, not a dependency:** if a test passes control rows to the pack models as dictionaries, give every row an explicit `reason_codes` key, including an empty list on `PASS` rows. WI-2.1.7 is expected to require it. The builder in df9e395 already sets it on every row.

Degraded and edge cases are covered by `degraded-prior`, `history-gap`, `missing-book`, `blocked` and the unknown-key error.

## Evidence and replay expectations

- The failed reconciliation check keeps its typed `EvidenceRef` in the pack and in the service result.
- A replay needs the case key and the pack's `data_version`, `service_version` and SHA-256 digest. The digest covers the complete pack.
- A content change needs a new `data_version` and a PRD update. Never update a pinned digest to make a test pass.
- This slice creates no run ID, manifest or telemetry event.

## Stop conditions

Stop and return to PM when:

- PRD-5.1-v2 is neither merged nor approved for stacking, or its fixture section has changed since 7ec2a47
- a pack does not match its pinned digest, or a service result differs from the PRD
- a passing result would require a change under `src/`, to a schema or to an existing pack
- the work appears to need WI-1.1.12, WI-2.1.7, WI-1.1.13 or a walker
- a new case, field or public name appears necessary

## Verification commands

Run from the repository root of the coding checkout, with its development environment active. `BASE` is the commit from which the coding branch was created.

```bash
python -m pytest -q tests/unit/scripts/test_daily_var_fixtures.py
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/ agent_runtime/
python -m mypy scripts/daily_var_fixtures.py
DRIFT_DIR="$(mktemp -d)"
python scripts/drift/run_all.py --fail-on-findings --artifact-dir "$DRIFT_DIR" --output "$DRIFT_DIR/report.json" --summary-output "$DRIFT_DIR/summary.md"
git diff --check "$BASE"..HEAD
git diff --name-only "$BASE"..HEAD
```

The last command must list only the three files in the target area.

## Review focus

- Rebuild at least one pack from the PRD alone, without the builder, and compare its digest.
- Confirm that the test digests came from the PRD and not from builder output.
- Confirm that no import or behaviour from WI-1.1.12, WI-2.1.7 or WI-1.1.13 is present.
- Confirm that the README describes only what exists after this slice.
- Confirm that nothing outside the target area changed.

## Suggested agent

Coding Agent, after the dispatch gate clears. Then an independent Review Agent and a human merge decision.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-5.1-v2 is linked and merged in PR #221, before this code.
2. **Scope clarity** - Purpose, scope and exclusions are explicit. One outcome: the synthetic packs with documentation and tests.
3. **Dependency clarity** - Every dependency is done. WI-1.1.12 and WI-2.1.7 are confirmed not needed.
4. **Target location** - Three exact files. No change under `src/`.
5. **Acceptance clarity** - All ten cases and nine digests have pass or fail criteria.
6. **Test clarity** - Unit tests are listed, including degraded, missing and error cases.
7. **Evidence / replay** - Evidence retention, pack identity and digest rules are explicit.
8. **Decision closure** - The PRD has no open question for this item. ADR-001 to ADR-004 exist.
9. **Shared infra** - Canon is linked. The existing evidence type is reused, with no adoption or migration impact.
