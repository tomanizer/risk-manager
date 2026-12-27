# PRD-5.1-v2: Daily Risk Investigation Orchestrator v2

## Header

- **PRD ID:** PRD-5.1-v2
- **Title:** Daily Risk Investigation Orchestrator v2, multi-walker investigation of a daily VaR move
- **Phase:** Phase 2
- **Status:** Ready for implementation. WI-5.1.5 is on `main` (PR #222). The repository owner approved the three-part split of the v2 run on 2026-12-27. WI-5.1.6 (contracts, identity and routing policy) is ready. WI-5.1.7 (live run) is blocked by WI-5.1.6 and WI-1.1.14, and WI-5.1.8 (saved results, replay and public export) is blocked by WI-5.1.7 and one open question. None of the three is built.
- **Layer:** Orchestrator
- **Primary owner:** Technical Owner, Daily Risk Investigation
- **Process owner:** Market Risk Process Owner
- **Control owner:** Risk Data / Production Controls Owner
- **Supersedes:** `archive/PRD-5.1-daily-risk-investigation-orchestrator-v1-archived.md` for new work
- **Upstream PRDs:** PRD-1.1-v2, PRD-2.1, PRD-4.1, PRD-4.2-v2, PRD-4.3
- **Related ADRs:** ADR-001, ADR-002, ADR-003, ADR-004
- **Related shared infra:** `docs/shared_infra/index.md`, `docs/shared_infra/telemetry.md`, `docs/shared_infra/adoption_matrix.md`

## Purpose

A market risk manager reviewing a daily VaR move needs to know what changed, whether the comparison can be used, what the evidence supports and what to ask next. The v2 run accepts targets chosen by the caller and returns typed evidence and one follow-up action for every one of them. It supports the daily monitoring and risk investigation processes in `docs/04_risk_manager_operating_model.md`. A human decides what to do with the result.

## Scope

In scope:

- matched synthetic risk and control packs for one desk over 60 business dates (WI-5.1.5)
- an additive entry point, `start_daily_run_v2`, that applies the control gate, routes eligible targets to the Quant and Time Series Walkers, and returns a replayable typed result (WI-5.1.6 to WI-5.1.8)

Out of scope:

- live data, durable storage, scheduling, retries and UI
- target selection or ranking by size of move
- position, scenario or risk-factor attribution, and any claim about what caused a move
- governance narrative, sign-off, approval and automatic closure
- new risk calculations, trust rules, walker classifications, evidence types or status vocabularies owned by another layer
- any change to v1 behaviour

## Methodology caveats

- The demonstration measure is `VAR_1D_99`: one-day VaR at 99% confidence. The run investigates reported VaR levels. It does not calculate VaR.
- PRD-1.1-v2 owns the equally weighted statistics over 60 business dates and the comparison of 10-date with 60-date dispersion. These describe how the reported number has moved. They are not market volatility.
- The valuation method, shock set, positions and risk-factor lineage behind the reported number are unknown to this workflow. An unusual move is therefore a prompt for review. It is not evidence of a market cause, a model weakness, a limit breach or a capital effect.
- A move and its control result are independent facts. A failed control does not prove that the move is false, and passing controls do not explain it.

## Compatibility with v1

WI-5.1.1 to WI-5.1.4 implemented the archived v1 contract. It still governs `start_daily_run`, `DailyRunResult`, the v1 run ID, operation names, gate precedence and timestamps. None of these change.

The v2 result has its own type and run ID. Both IDs use the `drun_` prefix, so consumers must use the result type or `orchestrator_version` to tell them apart. A v1 terminal status covers controls only. It must not be presented as a completed v2 investigation.

## Dependencies and sequencing

WI-5.1.5 depends only on contracts already implemented on `main`: the PRD-1.1-v2 and PRD-2.1 pack models and services, and the shared `EvidenceRef`. It must not import or wait for anything in the table below.

The v2 run (WI-5.1.6 to WI-5.1.8) waits for every row. "Done" means that both the specification and the implementation of the contract are on `main`. Every row has been done since 2026-12-27, apart from the exception-type gap noted in the first row. That gap does not affect WI-5.1.6. WI-5.1.7 waits for the fix in WI-1.1.14. This PRD states what the workflow needs from each one and does not define it.

| Contract needed by the v2 run | Owner | State at this revision |
| --- | --- | --- |
| Validated source observations, snapshot flags, replay identifiers and index construction | PRD-1.1-v2, WI-1.1.12, WI-1.1.14 | Done (PR #212, PR #213), with one gap: index construction raises `TypeError`, not the `ValueError` that PRD-1.1-v2 requires, when an unchecked pack copy holds a set or frozenset of snapshots or rows. WI-1.1.14 fixes this in the risk module. |
| Validated control input, and `validate_assessment` with and without a controls index | PRD-2.1, WI-2.1.7 | Done (PR #219, PR #220) |
| `PROFILE_WINDOW_DAYS`: the public length of the default profile window, 60 | PRD-1.1-v2, WI-1.1.13 | Done (PR #214, PR #215) |
| `get_profile_dates`: the business dates of that window from the pinned calendar, including dates without data | PRD-1.1-v2, WI-1.1.13 | Done (PR #214, PR #215) |
| `validate_profile_history`: rejects a summary, profile or history that disagrees with the pinned risk index | PRD-1.1-v2, WI-1.1.13 | Done (PR #214, PR #215) |
| `validate_saved_profile_history`: checks a stored profile against its stored history and dates without retrieval | PRD-1.1-v2, WI-1.1.13 | Done (PR #214, PR #215) |
| `validate_saved_profile_sources`: checks that all stored targets agree on snapshot IDs and dates without retrieval | PRD-1.1-v2, WI-1.1.13 | Done (PR #214, PR #215) |
| `summarize_change` returning `QuantInterpretation`, with telemetry and replay tests | PRD-4.2-v2, WI-4.2.5 to WI-4.2.7 | Done (PR #217, PR #225, PR #226, PR #227) |
| `assess_time_series` returning `TimeSeriesAssessment`, with telemetry | PRD-4.3, WI-4.3.2 to WI-4.3.4 | Done (PR #211, PR #218, PR #224) |
| `QuantInterpretation.validate_for_handoff()` | PRD-4.2-v2, WI-4.2.5 | Done (PR #216, PR #225) |
| `TimeSeriesAssessment.validate_for_handoff()`, and `WALKER_VERSION` exported from the Time Series package | PRD-4.3, WI-4.3.3 | Done (PR #211, PR #216, PR #218) |

If an accepted contract does not meet the need stated here, stop the affected slice and return the conflict to the PRD author. Do not add a private substitute to the orchestrator.

## Synthetic fixtures (WI-5.1.5)

### Deliverable

Create the module scripts/daily_var_fixtures.py (on `main` since PR #222). It builds typed packs in memory from the existing `RiskSummaryFixturePack` and `ControlsIntegrityFixturePack` models. It writes no pack files and leaves the existing sparse packs, default indexes and schemas unchanged. Add a section to `fixtures/README.md` covering the calendar, units, cases and replay inputs. Put tests in tests/unit/scripts/test_daily_var_fixtures.py.

Public names:

| Name | Contract |
| --- | --- |
| `CALENDAR` | Tuple of the 60 dates below |
| `MEASURE` | `MeasureType.VAR_1D_99` |
| `RATES`, `MISSING_BOOK` | The two `NodeRef` values below |
| `CASE_LABELS` | Mapping from case key to display label, in the order of the case table |
| `build_case(case: str = "jump") -> DailyVarCase` | Builds one case. An unknown key raises `ValueError`. |
| `DailyVarCase` | Frozen dataclass with the fields below |

`DailyVarCase` fields:

- `risk: FixtureIndex` and `controls: ControlsIntegrityFixtureIndex`, both newly built on every call
- `snapshot_id: str`
- `candidate_targets: tuple[NodeRef, ...]`
- `supersedes: str | None`, the key of the case that this case corrects. It is a case key and not a run ID.
- `as_of_date: date`, always 2026-03-27
- `measure_type: MeasureType`, always `MEASURE`

### Calendar, scope and units

- The calendar is every Monday to Friday from 2026-01-05 to 2026-03-27 inclusive: 12 weeks, 60 dates. It is synthetic and has no holiday adjustment. It is not the firm risk calendar.
- Both packs in a case use this same calendar. The controls pack sets `calendar_basis` to `Synthetic weekdays from 2026-01-05 to 2026-03-27 inclusive`.
- The current date is 2026-03-27 and its prior business date is 2026-03-26.
- Every value is a reported VaR level in GBP millions, so `120.0` means GBP 120m. The pack models have no unit field. The unit is stated by the `demo-gbp-millions-` prefix of the risk `data_version` and in the fixture documentation. No conversion is performed.

| Field | `RATES` | `MISSING_BOOK` |
| --- | --- | --- |
| `hierarchy_scope` | `LEGAL_ENTITY` | `LEGAL_ENTITY` |
| `legal_entity_id` | `LE-UK-BANK` | `LE-UK-BANK` |
| `node_level` | `DESK` | `BOOK` |
| `node_id` | `DESK_RATES_MACRO` | `BOOK_UK_SWAPS` |
| `node_name` | `Rates Macro` | `UK Swaps` |

`MISSING_BOOK` never has a risk or control row.

### Observations

Each row is one week, Monday to Friday. All other series are derived from these two.

| Week starting | Series A | Series B |
| --- | --- | --- |
| 2026-01-05 | 96.8, 97.4, 97.1, 98.2, 99.3 | 87.2, 86.3, 89.1, 88.4, 91.5 |
| 2026-01-12 | 98.7, 98.5, 99.2, 100.1, 99.8 | 94.2, 97.3, 95.1, 101.0, 109.6 |
| 2026-01-19 | 99.1, 98.4, 98.9, 97.3, 96.5 | 114.2, 123.0, 128.7, 126.8, 130.5 |
| 2026-01-26 | 95.7, 96.2, 97.1, 97.7, 97.2 | 123.9, 119.4, 120.1, 108.7, 103.0 |
| 2026-02-02 | 98.5, 99.6, 100.4, 99.5, 100.8 | 101.4, 98.8, 88.3, 82.7, 80.5 |
| 2026-02-09 | 101.1, 101.7, 102.3, 101.2, 100.9 | 76.4, 78.3, 72.2, 75.4, 76.5 |
| 2026-02-16 | 99.7, 100.3, 98.9, 99.5, 98.4 | 85.3, 87.9, 94.2, 93.4, 97.1 |
| 2026-02-23 | 97.9, 97.5, 97.8, 98.6, 99.2 | 96.8, 100.3, 118.2, 121.4, 120.0 |
| 2026-03-02 | 98.8, 100.1, 101.2, 100.4, 101.9 | 124.3, 131.0, 129.2, 126.5, 119.8 |
| 2026-03-09 | 102.2, 101.3, 100.7, 101.5, 100.2 | 115.3, 111.7, 107.2, 114.6, 111.5 |
| 2026-03-16 | 99.3, 98.2, 97.1, 98.8, 100.5 | 101.7, 90.2, 88.0, 85.9, 79.4 |
| 2026-03-23 | 102.1, 101.3, 99.2, 100.0, 120.0 | 81.1, 86.7, 95.4, 100.0, 101.0 |

### Pack construction

Every pack has one snapshot for each calendar date, in date order. The snapshot ID is `DEMO-` followed by the ISO date, for example `DEMO-2026-03-27`. The risk and control snapshots for a date share the same ID.

Risk packs:

- `service_version` is `risk-summary-fixture-pack-v1`, because the fixtures use the existing calculation rules.
- Every snapshot has `is_degraded = false` and one row for `RATES` and `MEASURE` with status `OK`, except where the table below says otherwise.

| Risk pack | `data_version` | Observations | SHA-256 |
| --- | --- | --- | --- |
| Jump | `demo-gbp-millions-jump-v1` | Series A | `93572059b962cc470c16613d750d66bf5da07138e08b1a320816b98651cd157c` |
| Flat | `demo-gbp-millions-flat-v1` | Series A with 2026-03-27 set to 100.0 | `02cbc67ee863bf13275eeb63f3277ecaa813d561ef84446b1922accbb76cd7b5` |
| Unstable | `demo-gbp-millions-unstable-v1` | Series B | `e24fe32a8c605a72ac17ea934a0bcba3a3804b4ca3ce6947292017712e85a90a` |
| Provisional | `demo-gbp-millions-revision-v1` | Series A with 2026-03-26 set to 96.8 and that row's status `DEGRADED` | `b31e3c95afd47259ea509cb5b78beb22b332236b69f68efaa9ad31fc41d47522` |
| Revised | `demo-gbp-millions-revision-v2` | Series A | `c3b2fff1f0b241a839d9f1470ccb87887a93194060986c87fe777ed69dcdd912` |
| Gap | `demo-gbp-millions-gap-v1` | Series A with no rows on 2026-02-18, 2026-02-19 and 2026-02-20. The three snapshots remain, with `rows` empty. | `52c022e9e8d20abb3d84e02ed27f239339cf604cb4540bf84c2ad9dcd63373b8` |

Control packs:

- `service_version` is `controls-integrity-fixture-pack-v1`.
- Every snapshot has five rows for `RATES` and `MEASURE`, in the required check order: `FRESHNESS`, `COMPLETENESS`, `LINEAGE`, `RECONCILIATION`, `PUBLICATION_READINESS`.
- Every check is `PASS` with empty `reason_codes`, empty `evidence_refs` and `is_row_degraded = false`, except where the table below says otherwise.

| Control pack | `data_version` | Difference | SHA-256 |
| --- | --- | --- | --- |
| Clean | `demo-controls-clean-v1` | None | `ddb727e61eb1ec6b5be10028a9eaf180adcaf6f3d3536fb68dbb5e7d64cf53e3` |
| Failed | `demo-controls-failed-v1` | The 2026-03-27 `RECONCILIATION` check is `FAIL`, as described below | `94c1ed149cb82c0c54acab8d0dc8b8611b8eb84f79e3f446ffe82a697b77b0f3` |
| Gap | `demo-controls-gap-v1` | No rows on the three gap dates. The snapshots remain. | `53fc3affb2aa12d5545f0146fb1d6cceda38cdf5a47426fca400c63da3c77462` |

The failed check has `reason_codes` of `RECONCILIATION_FAIL` only, `is_row_degraded = false` and one evidence reference:

- `evidence_type`: `reconciliation_break`
- `evidence_id`: `BRK-2026-03-27-DESK_RATES_MACRO`
- `source_as_of_date`: 2026-03-27
- `snapshot_id`: `DEMO-2026-03-27`

### Cases

Unless stated, a case requests snapshot `DEMO-2026-03-27` for `(RATES,)` and has `supersedes = None`.

| Key | Label | Risk pack | Control pack | Purpose |
| --- | --- | --- | --- | --- |
| `jump` | Daily increase | Jump | Clean | Large move after a low-dispersion history |
| `flat` | Unchanged VaR | Flat | Clean | No move. The first 59 observations match `jump`. |
| `unstable` | Small move, wide dispersion | Unstable | Clean | Small move in a widely dispersed history |
| `failed` | Reconciliation break | Jump | Failed | Same risk pack as `jump`, failed control |
| `flat-failed` | Break on a flat day | Flat | Failed | Same risk pack as `flat`, failed control |
| `degraded-prior` | Questionable prior | Provisional | Clean | Weak comparison despite passing controls |
| `corrected` | Corrected comparison | Revised | Clean | Corrected rerun with `supersedes = "degraded-prior"` |
| `history-gap` | Gap in history | Gap | Gap | Three missing dates outside the current and prior dates |
| `missing-book` | Missing book | Jump | Clean | Targets are `(RATES, MISSING_BOOK)` |
| `blocked` | Missing snapshot | Jump | Clean | Requests snapshot `DEMO-UNAVAILABLE` |

### Expected service results

WI-5.1.5 checks the packs through `get_risk_change_profile`, `get_risk_history` and `get_integrity_assessment`. Do not store calculated statistics or classifications in the packs or the builder. Decimals below are rounded to six places. Tests compare unrounded results with an absolute tolerance of `1e-6`.

For `RATES` on 2026-03-27:

| Risk pack | Prior, current | `delta_abs` | `delta_pct` | Points | Mean | Sample standard deviation | Minimum, maximum | Regime | Change flag | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jump, Revised | 100.0, 120.0 | 20.0 | 0.2 | 60 | 99.630000 | 3.130187 | 95.7, 120.0 | `LOW` | `RISING` | `OK` |
| Flat | 100.0, 100.0 | 0.0 | 0.0 | 60 | 99.296667 | 1.629284 | 95.7, 102.3 | `LOW` | `STABLE` | `OK` |
| Unstable | 100.0, 101.0 | 1.0 | 0.01 | 60 | 101.393333 | 16.709095 | 72.2, 131.0 | `ELEVATED` | `FALLING` | `OK` |
| Provisional | 96.8, 120.0 | 23.2 | 0.239669 | 59 | 99.623729 | 3.156675 | 95.7, 120.0 | `LOW` | `RISING` | `DEGRADED` |
| Gap | 100.0, 120.0 | 20.0 | 0.2 | 57 | 99.666667 | 3.206986 | 95.7, 120.0 | `LOW` | `RISING` | `DEGRADED` |

The jump itself causes the `RISING` flag. The same history with an unchanged last day is `STABLE`.

- Provisional: profile reasons are `COMPARE_POINT_DEGRADED:2026-03-26` then `DEGRADED_HISTORY_DATES:2026-03-26`. History is `DEGRADED` with 60 points and reason `DEGRADED_DATES:2026-03-26`.
- Gap: the profile reason is `MISSING_HISTORY_DATES:2026-02-18,2026-02-19,2026-02-20`. History is `PARTIAL` with 57 points and reason `MISSING_DATES:2026-02-18,2026-02-19,2026-02-20`.
- All other packs: no reasons, and history is `OK` with 60 points.
- Clean and Gap controls: `TRUSTED` with assessment status `OK` and no blocking or cautionary codes.
- Failed controls: `BLOCKED` with assessment status `OK`, blocking code `RECONCILIATION_FAIL` and the evidence reference retained on the fourth check.
- `missing-book`: for the second target, the profile and the assessment each return a `MISSING_NODE` service error. `get_risk_history` returns a `RiskHistorySeries` with no points and status `MISSING_NODE`.
- `blocked`: the profile and the assessment each return a `MISSING_SNAPSHOT` service error. `get_risk_history`, called with the requested snapshot ID, returns a `RiskHistorySeries` with no points and status `MISSING_SNAPSHOT`.

### Determinism and identity

- The builder uses only values stated in this section. It uses no random source, clock, environment variable, default fixture or network access.
- Repeated builds, in the same process or a new one, give byte-identical pack JSON.
- A pack is identified by its `data_version`, `service_version` and SHA-256 digest. A snapshot ID alone does not identify content, because every pack reuses the same IDs. `degraded-prior` and `corrected` differ in `data_version` and digest under the same snapshot ID.
- The digest is SHA-256, in lowercase hex, of the canonical JSON defined in "Run identity" applied to the complete pack in Pydantic JSON mode. A pack that does not match its pinned digest does not follow this section. Changing the content requires a new `data_version` and a PRD update.
- Packs that share a name in the tables have identical content wherever they are used.
- Each pack must validate against its existing JSON schema and reload from JSON as an equal pack.

The stricter input rules drafted under WI-1.1.12 and WI-2.1.7 are not requirements for WI-5.1.5. The values above are finite, fully specified and carry no surrounding whitespace, so they should not need to change when those rules are accepted.

Thirty-date calendars, constant series, zero or missing priors, degraded current values, control warnings and injected service errors are not demonstration cases. The v2 slices build them inside their own tests, as allocated in "Test intent for the v2 run".

## Entry point and request (WI-5.1.7)

Export `start_daily_run_v2`, `DailyRunResultV2` and the supporting v2 types from `src/orchestrators/daily_risk_investigation/`. The export is part of WI-5.1.8. The `RiskUnit` type and the `supersedes_run_id` model field are part of WI-5.1.6.

```python
def start_daily_run_v2(
    as_of_date: date,
    snapshot_id: str,
    candidate_targets: tuple[NodeRef, ...],
    measure_type: MeasureType,
    *,
    risk_fixture_index: FixtureIndex | None = None,
    controls_fixture_index: ControlsIntegrityFixtureIndex | None = None,
    unit: RiskUnit = RiskUnit.FIXTURE_UNITS,
    supersedes_run_id: str | None = None,
) -> DailyRunResultV2:
```

- `unit` is the closed enum `FIXTURE_UNITS` or `GBP_MILLIONS`. The default leaves currency and scale unspecified. The caller may state `GBP_MILLIONS` only for a pack documented in that unit. The run records the declaration and neither checks nor converts it.
- `snapshot_id` must be a nonblank string and `candidate_targets` a nonempty tuple of valid `NodeRef` values.
- An omitted index resolves once, at intake, to that module's default pack. Build the run's indexes from the complete packs at intake, and use those same packs for every call and for the manifest.
- If the snapshot ID exists in either pack for a different date, raise `ValueError`.
- Every upstream call uses the same date, measure, exact scope and explicit snapshot ID. There is no retry and no fallback to a latest snapshot.

Invalid requests, malformed packs and contradictory evidence raise `ValueError`. No result is returned and no completion event is emitted. Missing inputs are not exceptions. They are returned as the explicit outcomes below.

### Correction links

`supersedes_run_id` states that this run corrects an earlier one.

- It must be null or a complete run ID: `drun_` followed by exactly 64 lowercase hex digits and nothing else. Match the whole string, for example with Python's `re.fullmatch` and `drun_[0-9a-f]{64}`. Reject anything else, including a blank value, a fixture case key or a run ID followed by a newline.
- It is stored in the result and is part of the new run's identity.
- The run does not look up the earlier run, check that it exists or compare its content. The caller owns that claim.
- The earlier result is never changed or withdrawn, and it remains valid as a record of its own inputs.

## Result contract (WI-5.1.6)

All v2 models are frozen and reject unknown fields. Sequences are ordered tuples and classifications are closed enums. Absent results are null. Reuse v1's `ReadinessState`, `HandoffStatus`, `TerminalRunStatus` and `TargetHandoffEntry`.

### `DailyRunResultV2`

| Field | Meaning |
| --- | --- |
| `run_id` | See "Run identity" |
| `as_of_date`, `snapshot_id`, `measure_type`, `candidate_targets`, `unit`, `supersedes_run_id` | The request, unchanged |
| `manifest` | Pinned inputs and versions |
| `profile_dates` | Expected dates of the profile window, including dates without data. Empty when readiness is blocked. |
| `readiness_state`, `readiness_reason_codes` | Readiness result |
| `targets` | One `TargetResultV2` for each entry in `candidate_targets`, in the same order |
| `assessed_count` | Number of targets with outcome `ASSESSED` |
| `terminal_status`, `partial`, `degraded` | See "Completion" |
| `orchestrator_version` | `2.0.0` for this contract |
| `generated_at` | The latest `generated_at` of any returned control assessment, otherwise 18:00 UTC on `as_of_date` |

Any change to the v2 fields, enums, routing, completion or identity rules requires a new `orchestrator_version`.

### `TargetResultV2`

| Field | Meaning |
| --- | --- |
| `node_ref` | The requested target, including its display name |
| `outcome` | `ASSESSED`, `FAILED`, `EXCLUDED` or `SKIPPED` |
| `quality` | Risk quality, defined below |
| `assessment` | The complete `IntegrityAssessment`, unchanged |
| `control_handoff` | The v1 `TargetHandoffEntry` before any analytical caveat |
| `service_error` | A readiness, selection or control `ServiceError`, unchanged |
| `profile`, `history` | `RiskChangeProfile` and `RiskHistorySeries`, unchanged |
| `quant_interpretation`, `quant_service_error` | The Quant Walker result or its typed error, never both |
| `time_series_assessment`, `time_series_service_error` | The Time Series Walker result or its typed error, never both |
| `handoff_status` | Final handoff status. Null for `EXCLUDED` and `SKIPPED`. |
| `driver_status` | `UNCONFIRMED` or `NOT_ASSESSED` |
| `next_action` | One action from "Follow-up action" |

| Outcome | When it applies | Required evidence |
| --- | --- | --- |
| `SKIPPED` | Readiness blocked the run | The blocking service error only |
| `EXCLUDED` | The target is not in the ready snapshot | The `MISSING_NODE` service error only |
| `FAILED` | A selected target had a control or walker service error | Profile, history, control handoff and every result or error returned |
| `ASSESSED` | A control assessment was returned and no service failed, even when trust is blocked or unresolved | Assessment, profile, history and control handoff |

## Routing and trust gate (rules: WI-5.1.6, calls: WI-5.1.7)

### 1. Readiness and selection

Call `get_risk_summary` for the first candidate.

- `MISSING_SNAPSHOT` or `UNSUPPORTED_MEASURE` blocks the run. `readiness_state` is `BLOCKED` with that single reason code, and every candidate is `SKIPPED` with the same service error. No control or walker call is made.
- `MISSING_NODE` does not block the run. `readiness_reason_codes` is `READINESS_CANARY_MISSING_NODE`, as in v1, and that candidate is `EXCLUDED`.
- Any `RiskSummary` makes the run ready with no reason codes.

In a ready run, resolve the remaining candidates in order. A `MISSING_NODE` error makes that candidate `EXCLUDED`, wherever it is in the list. Any other selection error after readiness is a contradiction and raises `ValueError`. Keep repeated candidates as separate entries.

### 2. Control gate

Call the Data Controller Walker once for each selected target, before any interpretation. Confirm that a returned assessment is for the requested scope, measure, date and snapshot, and pass it to `validate_assessment` with the pinned controls index. Then apply the unchanged v1 gate:

| Control result | `control_handoff` status |
| --- | --- |
| Service error, including `MISSING_SNAPSHOT` or `MISSING_CONTROL_CONTEXT` | `HOLD_INVESTIGATION_FAILED` |
| Trust `BLOCKED` | `HOLD_BLOCKING_TRUST` |
| Trust `UNRESOLVED` | `HOLD_UNRESOLVED_TRUST` |
| Assessment `DEGRADED`, or trust `CAUTION` | `PROCEED_WITH_CAVEAT` |
| Trust `TRUSTED` and assessment `OK` | `READY_FOR_HANDOFF` |

### 3. Risk quality

Get the window with `get_profile_dates` and the pinned history with `get_risk_history` over its first and last dates. Do this on a hold as well, so that the facts remain visible. Pass the summary and history to `validate_profile_history` before calling either analytical walker (Quant or Time Series). The Data Controller Walker has already run in step 2. This first check cannot cover the two volatility classifications, because a summary does not carry them. Step 4 checks the final profile. The comparison date is the one resolved by the service. Never substitute an earlier available value for a missing one.

Use the first row that applies. The quality is `UNAVAILABLE` for skipped and excluded targets.

| Quality | Condition |
| --- | --- |
| `CURRENT_DEGRADED` | The current observation is degraded |
| `COMPARISON_MISSING` | There is no prior date, or no observation on it. This applies even if history gaps make the profile status `DEGRADED`. |
| `COMPARISON_DEGRADED` | The prior observation is degraded |
| `HISTORY_LIMITED` | Fewer than `PROFILE_WINDOW_DAYS` profile dates, a profile or history status other than `OK`, or either volatility classification is `INSUFFICIENT_HISTORY` |
| `USABLE` | None of the above |

Apply the table twice with the same rules:

1. **Before the walkers,** use the summary, the history and the profile dates. The volatility classifications are not yet available, so leave that condition out. This provisional quality decides walker eligibility.
2. **After step 4 has retrieved and checked the final profile,** apply the whole table. This is the recorded quality, and every later step uses it.

The second pass can only change `USABLE` to `HISTORY_LIMITED`. Both are eligible, so eligibility never changes.

A prior value of zero is present. Keep its signed change and null percentage, and continue as normal.

### 4. Interpretation

Call the walkers only when the control handoff is `READY_FOR_HANDOFF` or `PROCEED_WITH_CAVEAT` and the provisional quality is `USABLE` or `HISTORY_LIMITED`. In every other case call neither walker, and get the facts directly from `get_risk_change_profile`.

For an eligible target, call `summarize_change` and `assess_time_series` once each with the same pins and default options.

- Call `validate_for_handoff()` on each returned result, including when the other walker failed.
- When both walkers return a result, their nested profiles must be equal. Otherwise raise `ValueError`.
- If one walker returns a service error, keep the other result and use its profile. If both fail, get the profile directly.

Check the final `RiskChangeProfile` of every selected target, whether it came from a walker or directly, and on holds and unusable comparisons as well:

- Every field that it shares with `RiskSummary` must equal the selected summary. Otherwise raise `ValueError`.
- Pass the profile and the history to `validate_profile_history` with the pinned risk index. This compares `volatility_regime` and `volatility_change_flag` with the service result.

Only a profile that passes both checks may be returned or used in a later step.

The orchestrator never recalculates, merges or overwrites a walker classification.

### 5. Final handoff

Use the first row that applies.

| Condition | `handoff_status` |
| --- | --- |
| A control or walker service error | `HOLD_INVESTIGATION_FAILED` |
| The control handoff is a hold or `PROCEED_WITH_CAVEAT` | The control handoff status |
| Quality is not `USABLE`, or either walker returned a caveat | `PROCEED_WITH_CAVEAT` |
| Otherwise | `READY_FOR_HANDOFF` |

No later evidence can release a control hold. `READY_FOR_HANDOFF` means that the evidence is complete enough for a human to review. It does not mean that the move is acceptable, explained or approved.

### 6. Unconfirmed driver

Set `driver_status` to `UNCONFIRMED` when both walker interpretations are present, and to `NOT_ASSESSED` in every other case. There is no confirmed value. No v2 field may name or imply a cause.

### Follow-up action

Use the first row that applies. A renderer may supply fixed wording for each action.

| Condition | `next_action` | Question for the reviewer |
| --- | --- | --- |
| Skipped | `RESTORE_READINESS` | Is the pinned snapshot and measure available? |
| Excluded | `RESTORE_TARGET` | Is the requested scope present? |
| Trust blocked or unresolved | `RESOLVE_CONTROLS` | Can the controls owner resolve the failed or unknown checks and provide evidence? |
| Any service error | `RETRY_INVESTIGATION` | Which failed input or service must be restored before a rerun? |
| `CURRENT_DEGRADED` | `VALIDATE_CURRENT` | Can the owner verify or replace today's value? |
| `COMPARISON_MISSING` or `COMPARISON_DEGRADED` | `VALIDATE_COMPARISON` | Can the owner verify or restore the prior value? |
| Control handoff is `PROCEED_WITH_CAVEAT` | `REVIEW_CONTROL_CAVEATS` | Which warnings need investigation? |
| `HISTORY_LIMITED` | `REVIEW_HISTORY` | Is enough reliable history available? |
| Quant significance `HIGH` or `MODERATE` | `REQUEST_ATTRIBUTION` | Can the desk supply position and scenario attribution before closure? |
| Otherwise | `REVIEW_MOVE` | Do the move, dispersion and caveats need further investigation? |

Time Series classifications remain visible as evidence but do not change the action. Only their caveats affect the handoff.

### Completion

- `partial` is true when at least one but not every candidate is `ASSESSED`.
- `degraded` is true when any control assessment is `DEGRADED`, or any selected target has a quality other than `USABLE`.

Use the first row that applies for `terminal_status`.

| Condition | Status |
| --- | --- |
| Readiness blocked | `BLOCKED_READINESS` |
| No target assessed, including when all are excluded | `FAILED_ALL_TARGETS` |
| At least one target assessed and at least one failed | `COMPLETED_WITH_FAILURES` |
| Any target excluded, or any final handoff other than `READY_FOR_HANDOFF` | `COMPLETED_WITH_CAVEATS` |
| Every target assessed and ready | `COMPLETED` |

### Expected v2 results for the synthetic cases

`corrected` is run with the run ID of `degraded-prior`. All cases use `GBP_MILLIONS`. Each row describes `RATES` unless stated.

| Case | Quality | Final handoff | Driver | Action | Terminal status |
| --- | --- | --- | --- | --- | --- |
| `jump`, `corrected` | `USABLE` | `READY_FOR_HANDOFF` | `UNCONFIRMED` | `REQUEST_ATTRIBUTION` | `COMPLETED` |
| `flat`, `unstable` | `USABLE` | `READY_FOR_HANDOFF` | `UNCONFIRMED` | `REVIEW_MOVE` | `COMPLETED` |
| `failed`, `flat-failed` | `USABLE` | `HOLD_BLOCKING_TRUST` | `NOT_ASSESSED` | `RESOLVE_CONTROLS` | `COMPLETED_WITH_CAVEATS` |
| `degraded-prior` | `COMPARISON_DEGRADED` | `PROCEED_WITH_CAVEAT` | `NOT_ASSESSED` | `VALIDATE_COMPARISON` | `COMPLETED_WITH_CAVEATS` |
| `history-gap` | `HISTORY_LIMITED` | `PROCEED_WITH_CAVEAT` | `UNCONFIRMED` | `REVIEW_HISTORY` | `COMPLETED_WITH_CAVEATS` |
| `missing-book` | As `jump`; `UNAVAILABLE` for the book | As `jump`; null for the book | As `jump`; `NOT_ASSESSED` for the book | As `jump`; `RESTORE_TARGET` for the book | `COMPLETED_WITH_CAVEATS` |
| `blocked` | `UNAVAILABLE` | null | `NOT_ASSESSED` | `RESTORE_READINESS` | `BLOCKED_READINESS` |

`degraded` is true only for `degraded-prior` and `history-gap`. `partial` is true only for `missing-book`.

## Run identity (WI-5.1.6)

WI-5.1.6 owns the manifest and the run ID. WI-5.1.8 owns the proof that results are byte-identical in a new process.

Canonical JSON has sorted object keys, `,` and `:` separators without spaces, unescaped non-ASCII characters, ISO dates and preserved array order. It rejects non-finite numbers. Encode it as UTF-8. This matches Python's `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` on Pydantic JSON-mode output.

`manifest` holds:

- `risk` and `controls`, each with `data_version`, `service_version` and `sha256`. The digest covers the complete pack, including its calendar, every snapshot, row and evidence reference, even those the run did not read.
- `quant_version`, `time_series_version` and `orchestrator_version`, recorded in every run. The walker versions come from the exported constants `QUANT_WALKER_VERSION` in `src/walkers/quant/` and `WALKER_VERSION` in the Time Series package (PRD-4.3), including when no walker runs. A returned walker result must carry the same version.

`run_id` is `drun_` followed by the SHA-256 hex digest of the canonical JSON object with exactly these keys: `as_of_date`, `snapshot_id`, `candidate_targets`, `measure_type`, `unit`, `supersedes_run_id` and `manifest`. Targets are complete `NodeRef` objects in request order, including display names. Elapsed time, file paths and wall-clock time never enter the identity.

Equal inputs give byte-identical result JSON, including in a new process. Any change to the request, a pack or a version gives a different run ID, even when the snapshot ID is reused.

## Saved results (WI-5.1.8)

Building a result and reloading one from JSON apply the same rules. A contradiction raises `ValueError`. Validation retrieves no fixtures, calculates no risk statistics and calls no walker entry point. It proves that the result is consistent with itself. Proving the source content requires a replay with the original packs.

Before the risk model can fill in defaults, check `profile` and every nested walker copy:

- `delta_abs` and `delta_pct` must both be present as keys. Both are null without a prior value. Only `delta_pct` is null when the prior is zero. Both are populated for any other prior.
- `history_points_used` must be an integer and not a Boolean.

Then require:

1. the run ID recomputed from the stored request and manifest
2. `profile_dates` that are empty for a blocked run, and otherwise nonempty, strictly increasing, no longer than `PROFILE_WINDOW_DAYS` and ending on `as_of_date`
3. one target result for each candidate, in order, with evidence for the same scope, measure, date, snapshot and pinned versions
4. control assessments accepted by `validate_assessment` without an index
5. each profile and history accepted by `validate_saved_profile_history` with the stored `profile_dates`, and all selected pairs together accepted by `validate_saved_profile_sources`
6. nested walker profiles equal to the target profile, and walker results accepted by `validate_for_handoff()`
7. `readiness_state`, `readiness_reason_codes`, and each target's `outcome`, control handoff, quality, walker eligibility, final handoff, driver status, action, counts, flags, terminal status and timestamp equal to those the live rules derive from the stored evidence

Repeated targets have the same hierarchy scope, legal entity, node level and node ID. Apart from display names, their evidence, outcomes and actions must be identical. Reject opposing results for one scope even if each is consistent alone.

## Telemetry (WI-5.1.7)

Emit one `daily_run_v2` event for each returned result through the shared `emit_operation`, using the shared mapping from terminal status and `include_trace_context=False`. Include `run_id`, `snapshot_id`, `orchestrator_version`, `quant_version`, `time_series_version`, `requested_count` and `assessed_count`. The three versions equal the manifest values and are present in every event, including when no walker runs. The two walker versions have separate names because one run can use both walkers. Never log packs, results or evidence. WI-5.1.8 extends the `src/orchestrators/` note in the adoption matrix. Shared infrastructure does not change.

## Acceptance criteria

WI-5.1.5:

- the public names, calendar, targets, observations, controls and cases match "Synthetic fixtures" exactly
- all nine pinned pack digests match, in the same process and in a new one
- the existing services return every result in "Expected service results"
- both packs of every case validate against the existing schemas and survive a JSON round trip
- `jump` and `failed` share one risk pack, as do `flat` and `flat-failed`; the clean and failed control packs differ only in `data_version` and the final-day reconciliation check
- existing fixture files, default indexes and v1 results are unchanged

Each criterion below has one owner. The work items state where another slice checks it again.

WI-5.1.6:

- no result names a cause, and a held target never receives `REQUEST_ATTRIBUTION`
- a reused snapshot ID with changed content, versions or calendar gives a new run ID

WI-5.1.7:

- every synthetic case returns the result in "Expected v2 results for the synthetic cases"
- every requested target is accounted for in order, including first, last, all missing, repeated and blocked targets; a run with no assessed target never completes cleanly
- neither walker is called on a control hold, a degraded current value, or a missing or degraded comparison
- contradictory control, risk or walker evidence raises `ValueError` before it can affect a returned result

WI-5.1.8:

- saved results reload without retrieval, and every rule in "Saved results" has a rejection test
- v1 results, run IDs and events are unchanged

## Test intent for the v2 run

WI-5.1.7 owns every bullet except "Altered saved results", which WI-5.1.8 owns. WI-5.1.6 also checks the quality rule under "Prior values" and the model field under "Correction links". WI-5.1.8 checks correction links again on reload.

Beyond the synthetic cases, cover these with test-local packs:

- **Short calendar:** 30 valid observations on a 30-date calendar with passing controls. Both walkers run. Expect `HISTORY_LIMITED`, `degraded = true`, `PROCEED_WITH_CAVEAT` and `REVIEW_HISTORY`, even when both volatility classifications are available.
- **Constant series:** 60 equal nonzero values with passing controls. Expect `USABLE`, `LOW` and `STABLE`, a null z-score, `ZERO_VARIANCE_BASELINE` and both unavailable-score caveats. The run is `UNCONFIRMED`, `PROCEED_WITH_CAVEAT`, `REVIEW_MOVE` and `COMPLETED_WITH_CAVEATS`, with `degraded = false`.
- **Prior values:** zero, missing, first calendar date, and missing alongside other history gaps.
- **Controls:** warning, unknown check, degraded assessment, missing control context, and a control snapshot missing from an otherwise ready run.
- **Walker errors:** either or both walkers returning a typed error, including mixed success across targets.
- **Correction links:** null, a valid v1 or v2 run ID, blank text, a case key and a valid run ID followed by a newline.
- **Altered live profile:** a changed `volatility_regime` or `volatility_change_flag`, or a shared field that differs from the summary, in a profile from the walkers and in one retrieved directly on a hold. Each raises `ValueError`.
- **Altered saved results:** a percentage rounded in every stored copy, a calendar without a date still listed as a gap, a clean history with a false degradation reason, and conflicting snapshot IDs between targets.

## Issue decomposition guidance

1. WI-5.1.5 builds the synthetic packs, their documentation and tests. It can start as soon as this PRD is accepted.
2. WI-5.1.6 adds the v2 result types, the manifest and run ID, the pure routing rules and the checks on one target's evidence. It starts only after WI-5.1.5 and every contract it needs from "Dependencies and sequencing" are on `main`.
3. WI-5.1.7 adds `start_daily_run_v2` for live inputs: request checks, the control gate, retrieval, walker calls, final profile checks and telemetry. It starts after WI-5.1.6 and WI-1.1.14 merge.
4. WI-5.1.8 adds the run-level and saved-result checks, replay in a new process, the public exports and the adoption matrix note. It starts after WI-5.1.7 merges and the open question below is decided.

Each slice is one PR. No v2 name is exported from the package before WI-5.1.8.

## Reviewer guidance

- Rebuild at least one pack from this document alone and compare its digest.
- Check that WI-5.1.5 imports nothing from the dependency table.
- Check that the control gate runs first and that no later step can release a hold.
- Check that facts remain visible on holds without interpretation.
- Check that the orchestrator adds no calculation, trust rule or walker classification.

## Open questions

One question is open, for the repository owner. It blocks WI-5.1.8 only.

**Must a saved run reload when its manifest names an older version of a walker that returned no result in that run?** This arises when every target was held, unusable, excluded or skipped, and when that walker returned only errors.

If a run holds a result from that walker, the answer is already settled: `validate_for_handoff()` rejects a result from another version (PRD-4.2-v2 and PRD-4.3), so the run is rejected. Without such a result, the text of this PRD supports both answers:

- For rejecting: "Saved results" says that building and reloading apply the same rules, and "Run identity" takes the walker versions from the current constants even when no walker runs.
- For reloading: none of the numbered "Saved results" rules compares the manifest with the current constants, and validation proves only that a result is consistent with itself.

ADR-002 and ADR-003 require version metadata but set no reload rule. The archived v1 contract has no saved-result validation.

| Option | Consequence |
| --- | --- |
| A. Reload it. Treat the manifest version as a record, and compare it with the current constant only through a returned walker result. | Held and blocked runs stay readable after a walker upgrade. An invented but nonblank version is not detected without a replay. Runs saved on the same day can differ in whether they reload. |
| B. Reject it. Require both manifest versions to equal the current constants. | One simple rule for every run. Any walker upgrade makes all earlier saved runs unreadable by current code, even where the walker contributed nothing. They need the code of their own version. |

The PRD author, an AI model, recommends option A. No stored evidence in such a run depends on the older walker rules, and the run ID still protects the recorded version. This recommendation is not a decision. After the owner decides, add the rule to "Saved results" before WI-5.1.8 starts.

WI-5.1.5, WI-5.1.6 and WI-5.1.7 have no open workflow decision. WI-5.1.6 is ready for coding.
