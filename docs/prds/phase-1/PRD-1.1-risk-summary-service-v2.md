# PRD-1.1: Risk Summary Service v2

## Header

- **PRD ID:** PRD-1.1-v2
- **Title:** Risk Summary Service
- **Phase:** Phase 1
- **Status:** Ready for implementation
- **Module:** Risk Analytics
- **Type:** Deterministic service
- **Primary owner:** Technical Owner, Risk Analytics
- **Business owner:** Market Risk Reporting Owner
- **Control owner:** Risk Data / Controls Owner
- **Supersedes:** `archive/PRD-1.1-risk-summary-service-v1-archived.md` for implementation planning

## Purpose

Provide the canonical deterministic service for retrieving daily VaR and Expected Shortfall summaries across the risk hierarchy.

This version refines the original PRD by adding explicit scope semantics for top-of-house versus legal-entity views, and by separating first-order delta moves from second-order volatility-aware risk change.

## Why this exists

Today, many downstream processes need the same core question answered:

- what is the current VaR or ES for a node?
- what changed versus the comparison date?
- what is the recent history?
- is the answer complete, partial, or degraded?
- has the node merely moved, or has its risk become more unstable?

This service gives one governed answer instead of many inconsistent ones.

## In scope

- Retrieve daily VaR and ES summary for a target node
- Support hierarchy levels:
  - firm
  - division
  - area
  - desk
  - book
  - position
  - trade
- Support hierarchy scopes:
  - top of house
  - legal entity
- Support comparison to prior business day or explicit comparison date
- Return:
  - current value
  - prior value
  - absolute delta
  - percentage delta
  - rolling statistics
  - volatility-aware change flags
  - data status / completeness flags
- Support history retrieval over a date range
- Use typed schemas only
- Use deterministic fixtures and replay-friendly interfaces
- Preserve snapshot metadata and service version metadata

## Out of scope

- Risk-factor decomposition
- Contributor ranking
- Greek explain
- PnL vectors
- limit checks
- FRTB PLA / HPL / RTPL logic
- narrative generation
- agent reasoning
- UI rendering
- approvals or workflow orchestration
- FX conversion

## Consumers

Primary consumers:

- Quant Walker
- Time Series Walker
- Governance / Reporting Walker
- Capital & Desk Status module
- Daily Risk Investigation orchestrator

Secondary consumers:

- analyst review UI
- dashboards
- replay harness
- test fixtures

## Core principles

- deterministic core, no LLM logic
- one canonical answer per request
- explicit degraded states
- replayable by snapshot and date
- typed contracts only
- no hidden business logic in consumers
- first-order and second-order change are distinct concepts

## Canonical concepts

### Supported measures

- `VAR_1D_99`
- `VAR_10D_99`
- `ES_97_5`

### Supported node reference

A target must be expressed as a typed hierarchy address plus scope context, not a free-text string.

A valid `node_ref` must include:

- hierarchy level
- stable node identifier
- hierarchy scope
- legal entity identifier when scope = `LEGAL_ENTITY`

### Hierarchy scope model

The service must support two hierarchy scopes:

- `TOP_OF_HOUSE`: the full firm-wide hierarchy across all included legal entities
- `LEGAL_ENTITY`: a hierarchy scoped to a single legal entity

A hierarchy path is therefore not sufficient on its own. A node reference must always be interpreted together with its scope context.

Examples:

- Top-of-house desk view: desk `Rates Macro` across the full firm
- Legal-entity desk view: desk `Rates Macro` within legal entity `LE-UK-BANK`

The same logical hierarchy levels may exist in both scopes.

### Reporting currency

- v1 returns values only in the canonical base reporting currency stored in the source snapshot
- v1 does not accept a `currency` input parameter
- v1 does not perform FX conversion

## Numeric fixture rows

### Row intake

- a populated row represents one finite numeric observation
- the fixture schema and loader accept only `OK` or `DEGRADED` as a row status
- a row `value` accepts finite integer and floating-point inputs; it rejects Booleans, strings (including numeric text), null, NaN, infinities, and integers too large for a finite binary64 value
- invalid rows are rejected before indexing, never dropped, repaired, or marked degraded
- a missing observation is represented by omitting the row; retrieval owns the missing, partial, and unsupported outcomes
- the loader is authoritative for finiteness, because JSON Schema `number` cannot express the binary64 range

### Snapshot quality and degraded observations

- a snapshot's `is_degraded` must be a real Boolean in both the fixture schema and the loader; numbers, strings, and null are rejected without coercion
- a snapshot marked degraded makes each of its points degraded even if the row says `OK`
- a degraded observation and its status stay in dated history but are excluded from rolling and volatility statistics
- affected current, comparison, and history results keep the existing degraded status and dated reasons, including a defective comparison on a clean current day

### Replay identifiers

`snapshot_id`, `data_version`, and `service_version` must be strings containing at least one non-whitespace character. An invalid identifier is rejected, not trimmed or defaulted. The rule applies wherever the field exists:

| Surface | Fields |
| --- | --- |
| fixture schema and loader | `service_version` and `data_version` on the pack, `snapshot_id` on each snapshot |
| `RiskHistoryPoint` | `snapshot_id` |
| `RiskHistorySeries` | `service_version` |
| `RiskSummary`, `RiskDelta`, `RiskChangeProfile` | `snapshot_id`, `data_version`, `service_version` |

### Index construction

- building a `FixtureIndex` revalidates the complete pack under the rules above, including nested typed snapshots and rows altered through unchecked model copies
- construction fails before any lookup is possible, and a successful index uses the revalidated pack
- if an unchecked copy holds any container other than a tuple for `snapshots` or for a snapshot's `rows`, such as a set, construction raises `ValueError`, including when the fault stops the pack from being read for revalidation
- `FixtureIndex` is the recheck boundary for source observations; output models are not required to revalidate nested objects that are already typed

### Returned numbers

- every populated current, prior, delta, rolling-statistic, and history value must be finite
- a non-finite returned field, or a sample standard deviation that overflows (including the short-window deviation behind `volatility_change_flag`), raises an error before anything is returned or serialized
- an overflow is never replaced with null or an invented bound; for example, a prior of `1e-308` and a current value of `120` have no finite binary64 percentage change, so the result is rejected
- intermediate classification ratios may overflow when all returned values are finite; the existing volatility bands still apply
- a zero prior remains valid: `delta_abs` keeps its signed change and `delta_pct` is null
- strict numeric input types apply to fixture-row `value` and `RiskHistoryPoint.value` only; for numeric fields on `RiskSummary`, `RiskDelta`, and `RiskChangeProfile`, v1 requires finiteness but does not require rejection of Booleans or numeric strings

### Validation error channel

- failures of the rules in this section raise `ValueError`; Pydantic's `ValidationError` is a subclass and satisfies this contract
- they are not returned as a `ServiceError` or `RequestValidationFailure`, encoded as a canonical status, or converted to a degraded result
- they are distinct from request validation: the request may be valid while the source pack or a computed result is not

## Inputs

### Required inputs for as-of-date retrieval

- `node_ref`
- `as_of_date`
- `measure_type`

These apply to `get_risk_summary`, `get_risk_delta`, and `get_risk_change_profile`.

### Optional inputs for as-of-date retrieval

The following optional inputs apply to `get_risk_summary`, `get_risk_delta`, and `get_risk_change_profile`:

- `compare_to_date`
- `snapshot_id`

The following optional inputs apply to `get_risk_summary` and `get_risk_change_profile` only. `get_risk_delta` does not accept these inputs:

- `lookback_window`
- `require_complete`

`get_risk_history` uses the dedicated request shape defined in the API surface section below.

### Input rules

- if `compare_to_date` is omitted, default to prior business day as determined by the canonical risk business-day resolver
- the authoritative business-day calendar for production is the firm risk calendar used by the canonical snapshot process
- fixture and replay implementations must use the calendar pinned to the fixture or snapshot metadata
- no consumer may infer business days independently
- for `get_risk_summary` and `get_risk_change_profile`, if `lookback_window` is omitted, use a default lookback window of `60` business days
- `lookback_window` is measured in business days from the canonical risk calendar only, using the canonical risk business-day resolver
- for `get_risk_summary` and `get_risk_change_profile`, a `lookback_window` of `N` means a window of exactly `N` business days ending on `as_of_date`, inclusive of `as_of_date`; the start date is the `(N-1)`th prior business day from `as_of_date` per the canonical risk business-day resolver
- in v1, `get_risk_summary` and `get_risk_change_profile` accept `lookback_window` only when omitted or explicitly set to `60`; any other value is an unsupported request
- `lookback_window` and `require_complete` do not apply to `get_risk_delta`
- if `require_complete=true`, partial results must return an explicit degraded error/status
- if `snapshot_id` is provided for as-of-date retrieval, retrieval must be pinned to that snapshot
- if `hierarchy_scope = TOP_OF_HOUSE`, `legal_entity_id` must be null
- if `hierarchy_scope = LEGAL_ENTITY`, `legal_entity_id` is required
- node resolution must be exact within the selected scope
- a node identifier valid in one scope must not be assumed valid in another scope
- for `get_risk_history`, `start_date` and `end_date` define an inclusive date range
- for `get_risk_history`, `start_date` must be on or before `end_date`
- for `get_risk_history`, if `snapshot_id` is provided, it is the anchor snapshot for the request and must resolve to a snapshot whose `as_of_date` equals `end_date`
- for `get_risk_history`, `snapshot_id` pins the request context, but returned `RiskHistoryPoint.snapshot_id` values remain the per-point source snapshot ids for each returned date
- for `get_risk_history`, the pinned dataset context is the broader canonical dataset selected for the request by scope plus anchor-snapshot/date context, not only the row lookup at `end_date`
- for `get_risk_history`, node resolution is performed against that pinned dataset context across its available history
- if `snapshot_id` is omitted for `get_risk_history`, the request is anchored to the canonical dataset selected by the service for `end_date`
- for `get_risk_history`, `require_complete=true` upgrades otherwise partial history results to `DEGRADED`

## Outputs

### Primary output: `RiskSummary`

Fields:

- `node_ref`
- `node_level`
- `hierarchy_scope`
- `legal_entity_id`
- `measure_type`
- `as_of_date`
- `compare_to_date`
- `current_value`
- `previous_value`
- `delta_abs`
- `delta_pct`
- `rolling_mean`
- `rolling_std` (sample standard deviation, ddof = 1)
- `rolling_min`
- `rolling_max`
- `history_points_used`
- `status`
- `status_reasons`
- `snapshot_id`
- `data_version`
- `service_version`
- `generated_at`

### Secondary output: `RiskHistoryPoint`

Each point carries a finite observation with status `OK` or `DEGRADED` only, enforced in the point model itself. `value` follows the same strict numeric validation as fixture rows. Missing dates appear as gaps and are described on the enclosing series.

Fields:

- `node_ref`
- `measure_type`
- `date`
- `value`
- `snapshot_id`
- `status`

### Secondary output: `RiskHistorySeries`

Fields:

- `node_ref`
- `measure_type`
- `start_date`
- `end_date`
- `points`
- `status`
- `status_reasons`
- `service_version`

### Secondary output: `RiskDelta`

Fields:

- `node_ref`
- `node_level`
- `hierarchy_scope`
- `legal_entity_id`
- `measure_type`
- `as_of_date`
- `compare_to_date`
- `current_value`
- `previous_value`
- `delta_abs`
- `delta_pct`
- `status`
- `status_reasons`
- `snapshot_id`
- `data_version`
- `service_version`
- `generated_at`

`RiskDelta` is a first-order change object only. It captures current value, comparison value, and direct movement. It does not by itself represent second-order volatility or regime instability.

### Secondary output: `RiskChangeProfile`

Fields:

- `node_ref`
- `node_level`
- `hierarchy_scope`
- `legal_entity_id`
- `measure_type`
- `as_of_date`
- `compare_to_date`
- `current_value`
- `previous_value`
- `delta_abs`
- `delta_pct`
- `rolling_mean`
- `rolling_std` (sample standard deviation, ddof = 1)
- `rolling_min`
- `rolling_max`
- `volatility_regime`
- `volatility_change_flag`
- `history_points_used`
- `status`
- `status_reasons`
- `snapshot_id`
- `data_version`
- `service_version`
- `generated_at`

`RiskSummary`, `RiskDelta`, and `RiskChangeProfile` retain top-level `node_level`, `hierarchy_scope`, and `legal_entity_id` as denormalized convenience fields for exports, dashboards, and downstream consumers. These fields must always mirror `node_ref` exactly. `node_ref` remains the canonical source of truth.

### Delta field semantics (normative)

The following first-order delta rules are deterministic and apply consistently to all as-of-date object outputs where delta fields exist: `RiskDelta`, `RiskSummary`, and `RiskChangeProfile`.

Definitions:

- `delta_abs = current_value - previous_value` when `previous_value` is not null
- `delta_pct = delta_abs / abs(previous_value)` when `previous_value` is not null and `previous_value != 0`

Null and zero handling:

- if `previous_value` is null, both `delta_abs` and `delta_pct` are null
- if `previous_value == 0`, `delta_abs` is computed per the rule above and `delta_pct` is null

### Volatility regime

Allowed values:

- `LOW`
- `NORMAL`
- `ELEVATED`
- `HIGH`
- `INSUFFICIENT_HISTORY`

### Volatility change flag

Allowed values:

- `STABLE`
- `RISING`
- `FALLING`
- `INSUFFICIENT_HISTORY`

## Volatility policy

### Window policy

- `baseline_window = 60` business days
- `short_window = 10` business days
- both windows are anchored on `as_of_date`
- both windows are inclusive of `as_of_date`
- both windows use only the canonical risk business-day resolver
- the baseline window applies to `get_risk_summary` rolling statistics and to `get_risk_change_profile`
- the short window applies only to `get_risk_change_profile`

### Regime calculation

For `RiskChangeProfile`, `volatility_regime` is derived from a scale-normalized dispersion ratio rather than from raw `rolling_std` alone.

Definitions:

- `reference_level = max(abs(current_value), abs(rolling_mean))`
- `volatility_ratio = rolling_std / reference_level`

Rules:

- if `reference_level == 0` and `rolling_std == 0`, classify `LOW`
- if `reference_level == 0` and `rolling_std > 0`, classify `HIGH`
- otherwise apply these bands:
  - `LOW` when `volatility_ratio < 0.05`
  - `NORMAL` when `0.05 <= volatility_ratio < 0.15`
  - `ELEVATED` when `0.15 <= volatility_ratio < 0.30`
  - `HIGH` when `volatility_ratio >= 0.30`

### Change-flag calculation

For `RiskChangeProfile`, `volatility_change_flag` is derived from short-window versus baseline-window dispersion.

Definitions:

- `short_std` = sample standard deviation over the 10-business-day short window
- `baseline_std` = sample standard deviation over the 60-business-day baseline window

Rules:

- if `baseline_std == 0` and `short_std == 0`, classify `STABLE`
- if `baseline_std == 0` and `short_std > 0`, classify `RISING`
- otherwise compute `dispersion_change_ratio = short_std / baseline_std`
- apply these bands:
  - `FALLING` when `dispersion_change_ratio <= 0.80`
  - `STABLE` when `0.80 < dispersion_change_ratio < 1.20`
  - `RISING` when `dispersion_change_ratio >= 1.20`

### Minimum-history rules

- `rolling_mean`, `rolling_min`, and `rolling_max` require at least 1 valid point
- `rolling_std` requires at least 2 valid points
- `volatility_regime` requires at least 20 valid points in the 60-business-day baseline window, otherwise `INSUFFICIENT_HISTORY`
- `volatility_change_flag` requires at least 5 valid points in the 10-business-day short window and at least 20 valid points in the 60-business-day baseline window, otherwise `INSUFFICIENT_HISTORY`
- degraded or invalid historical rows are excluded from volatility calculations
- if exclusions reduce the valid-point count below the required minimum, the affected volatility output must be `INSUFFICIENT_HISTORY`

## Status model

Canonical status vocabulary across service operations:

- `OK`
- `PARTIAL`
- `MISSING_COMPARE`
- `MISSING_HISTORY`
- `MISSING_NODE`
- `MISSING_SNAPSHOT`
- `UNSUPPORTED_MEASURE`
- `DEGRADED`

Rules:

- status must always be explicit
- exactly one canonical status must be returned for a given response or typed service error
- `status_reasons` carries secondary detail and supporting diagnostics
- this vocabulary is shared across object-returning outcomes and typed service-error outcomes; it does not imply that every status is representable inside every returned object
- typed request validation failures sit outside returned-object status encoding and must not fabricate `RiskDelta`, `RiskSummary`, or `RiskChangeProfile` objects
- source-pack and returned-number validation failures defined in `Numeric fixture rows` also sit outside returned-object status encoding and raise `ValueError`; an invalid pack yields no index, so no canonical status is evaluated against it, and a non-finite result is raised in place of the in-object status it would otherwise have carried
- this PRD governs which canonical outcome category applies; it does not redesign the repository's shared typed service-error or request-validation envelope
- for `get_risk_delta`, `get_risk_summary`, and `get_risk_change_profile`, a typed object is returned only when a current scoped point exists and the required current-value plus replay/version fields can be populated honestly
- for `get_risk_delta` in v1, reachable in-object statuses are `OK`, `DEGRADED`, and `MISSING_COMPARE`
- for `get_risk_summary` and `get_risk_change_profile` in v1, reachable in-object statuses are `OK`, `DEGRADED`, `MISSING_COMPARE`, and `MISSING_HISTORY`
- for as-of-date retrieval in v1, `UNSUPPORTED_MEASURE`, `MISSING_SNAPSHOT`, and `MISSING_NODE` are typed service-error outcomes, not partially populated `RiskDelta`, `RiskSummary`, or `RiskChangeProfile` objects
- for as-of-date retrieval in v1, `PARTIAL` is not returned inside `RiskDelta`, `RiskSummary`, or `RiskChangeProfile`; it remains available for operation-specific use such as `RiskHistorySeries`
- for `RiskSummary` and `RiskChangeProfile`, conditions that would produce `PARTIAL` on an underlying history retrieval, such as sparse valid points in range, must be surfaced as in-object `DEGRADED` rather than `PARTIAL`
- as-of-date retrieval outcome precedence is:
  1. typed request validation failure
  2. typed service error `UNSUPPORTED_MEASURE`
  3. typed service error `MISSING_SNAPSHOT`
  4. typed service error `MISSING_NODE`
  5. in-object `DEGRADED`
  6. in-object `MISSING_COMPARE`
  7. in-object `MISSING_HISTORY`
  8. in-object `OK`

For `RiskHistorySeries`, status precedence is:

1. `UNSUPPORTED_MEASURE`
2. `MISSING_SNAPSHOT`
3. `MISSING_NODE`
4. `DEGRADED`
5. `MISSING_HISTORY`
6. `PARTIAL`
7. `OK`

## Volatility-aware change concepts

This service distinguishes between:

- first-order change: the movement between current and comparison value
- second-order risk: the instability or variability of the series over the lookback window

First-order change is represented by absolute and percentage delta.

Second-order risk is represented by rolling dispersion and related volatility flags derived from the pinned history window.

In v1, second-order risk is descriptive and deterministic. It does not introduce stochastic forecasting or scenario simulation.

## API surface

### `get_risk_summary`

Purpose:
Return current summary plus comparison and rolling stats.

Inputs:

- `node_ref`
- `as_of_date`
- `measure_type`
- `compare_to_date=None`
- `lookback_window=60`
- `require_complete=False`
- `snapshot_id=None`

Returns:

- `RiskSummary` when a current scoped point exists for the requested `as_of_date`
- typed service error `UNSUPPORTED_MEASURE` when the requested `measure_type` is outside this operation's governed contract
- typed service error `MISSING_SNAPSHOT` or `MISSING_NODE` when no current scoped point can be returned honestly
- typed request validation failure for invalid request inputs

The default `lookback_window=60` applies here as 60 business days ending on `as_of_date`, inclusive of `as_of_date`.

### `get_risk_history`

Purpose:
Return dated history for a node and measure.

Inputs:

- `node_ref`
- `measure_type`
- `start_date`
- `end_date`
- `require_complete=False`
- `snapshot_id=None`

Returns:

- `RiskHistorySeries`

### `get_risk_delta`

Purpose:
Return a minimal first-order delta-focused object for fast consumers.

Inputs:

- `node_ref`
- `as_of_date`
- `measure_type`
- `compare_to_date=None`
- `snapshot_id=None`

Returns:

- `RiskDelta` when a current scoped point exists for the requested `as_of_date`
- typed service error `UNSUPPORTED_MEASURE` when the requested `measure_type` is outside this operation's governed contract
- typed service error `MISSING_SNAPSHOT` or `MISSING_NODE` when no current scoped point can be returned honestly
- typed request validation failure for invalid request inputs

### `get_risk_change_profile`

Purpose:
Return first-order change plus second-order volatility context for consumers that need more than a simple delta.

Inputs:

- `node_ref`
- `as_of_date`
- `measure_type`
- `compare_to_date=None`
- `lookback_window=60`
- `require_complete=False`
- `snapshot_id=None`

Returns:

- `RiskChangeProfile` when a current scoped point exists for the requested `as_of_date`
- typed service error `UNSUPPORTED_MEASURE` when the requested `measure_type` is outside this operation's governed contract
- typed service error `MISSING_SNAPSHOT` or `MISSING_NODE` when no current scoped point can be returned honestly
- typed request validation failure for invalid request inputs

The default `lookback_window=60` applies here as 60 business days ending on `as_of_date`, inclusive of `as_of_date`.

## Profile window and history validation

### Purpose and boundary

Consumers such as the Daily Risk Investigation orchestrator need the dates of the default profile window, and need to know that a summary or profile and its dated history describe the same observations, both when retrieved and after reload.

The risk analytics module owns these checks. They are deterministic and read-only. They add no retrieval operation, statistic, status or threshold, and consumers must not reimplement them. Export these names from `src.modules.risk_analytics`:

| Public name | Contract |
| --- | --- |
| `PROFILE_WINDOW_DAYS: int` | `60`, the `baseline_window` of the volatility policy. It is not configurable. |
| `get_profile_dates(as_of_date: date, *, fixture_index: FixtureIndex) -> tuple[date, ...]` | Returns the business dates of the default window |
| `validate_profile_history(summary: RiskSummary, history: RiskHistorySeries, *, fixture_index: FixtureIndex) -> None` | Live check: the pair equals what the pinned index produces |
| `validate_saved_profile_history(summary: RiskSummary, history: RiskHistorySeries, *, profile_dates: tuple[date, ...]) -> None` | Saved check: one stored pair agrees with itself and its stored dates |
| `validate_saved_profile_sources(evidence: tuple[tuple[RiskSummary, RiskHistorySeries], ...]) -> None` | Saved check: stored pairs can share one source pack |

Rules common to all four functions:

- `summary` may be a `RiskSummary` or a `RiskChangeProfile`
- the live and saved history checks cover the default request only: comparison with the prior business day, `lookback_window=60` and `require_complete=False`; a result that differs because other options were used is rejected
- every contradiction raises `ValueError`; the subclasses `BusinessDayResolutionError` and Pydantic's `ValidationError` satisfy this contract; no `ServiceError`, canonical status or degraded result is returned
- validators return `None` on success and never change, repair or complete the evidence
- arguments must be instances of the annotated types; callers handle a `ServiceError` before calling, and the exception for a wrongly typed argument is not specified
- the functions call no public retrieval operation and emit no telemetry event, so `docs/shared_infra/telemetry.md` and the adoption matrix are unaffected
- the saved checks use only their arguments: no fixture index, file or default pack
- numbers are compared for exact binary64 equality with no tolerance; positive and negative zero are equal, and null equals only null
- the delta tolerance of the standalone output models is unchanged and does not apply here

### Window and dates

`get_profile_dates` uses the calendar of the supplied index and the same window as `get_risk_change_profile`:

- it returns up to `PROFILE_WINDOW_DAYS` calendar dates in ascending order, ending on and including `as_of_date`
- if the calendar has fewer dates up to the anchor, it returns all of them; on the first calendar date it returns that date alone; it does not pad, and a short window does not by itself change any service status
- a date with a missing snapshot, a missing row or a degraded observation still occupies its place in the window and is returned
- an `as_of_date` outside the calendar raises `BusinessDayResolutionError`
- a calendar date is accepted even if its snapshot is missing, because the function does not read snapshots

The comparison date is the date immediately before the anchor in this window. It is null when the window has one date. An earlier observation is never substituted for a missing one.

A consumer retrieves the matching history by passing the first and last returned dates to `get_risk_history`.

### Live agreement: `validate_profile_history`

The check applies the service's own calculation rules to the same index. It requires:

- the summary's `snapshot_id` exists in the index, belongs to `as_of_date` and has a row for the scope and measure
- every `RiskSummary` field equals the service result for the default request, including the comparison date, deltas, rolling statistics, count, status, ordered reasons, `data_version`, `service_version` and `generated_at`
- for a `RiskChangeProfile`, `volatility_regime` and `volatility_change_flag` also equal the service result
- the history equals the service result for the window in every field: scope, measure, bounds, points, status, ordered reasons and `service_version`
- the history therefore has exactly one point for each available observation, in calendar order, with its source date, value, snapshot ID and effective quality; an omitted, invented, repeated, reordered or relabelled point is rejected, and a genuine gap is accepted

### Saved agreement: `validate_saved_profile_history`

#### Identity and window

- `profile_dates` is nonempty, strictly increasing, no longer than `PROFILE_WINDOW_DAYS`, and ends on the summary's `as_of_date`
- the history's `start_date` and `end_date` are the first and last of those dates
- summary, history and every point have the same measure and the same complete `NodeRef`, including `node_name`
- summary and history have the same `service_version`; `data_version` exists only on the summary and cannot be cross-checked here
- `generated_at` is the service's deterministic value, 18:00 UTC on `as_of_date`

#### Observations and deltas

- every populated number in the summary and history is finite, even if an unchecked model copy bypassed model validation
- points are an ordered subset of `profile_dates`, with unique dates, unique snapshot IDs and status `OK` or `DEGRADED`
- the anchor point exists and matches `current_value` and the summary's `snapshot_id`
- `compare_to_date` follows the window rule above; `previous_value` equals the point on that date, including a degraded point, and is null when there is no such point
- `delta_abs` and `delta_pct` equal the unrounded results of `Delta field semantics (normative)`, including nulls
- `history_points_used` equals the number of `OK` points

#### Rolling fields

These checks use `OK` points only. They do not recalculate the mean, standard deviation or volatility classifications.

- with no `OK` point, all four rolling fields are null
- otherwise `rolling_min` and `rolling_max` equal the observed extremes, and `rolling_mean` lies between them inclusive
- `rolling_std` is null below two `OK` points; from two onwards it is populated and nonnegative, and it is zero when all values are equal
- when values differ, `rolling_std` is positive, except that zero is accepted if the range is at most five times the smallest positive binary64 value (`5e-324`); in a window of up to 60 points a genuine deviation can round to zero only within that range
- for a `RiskChangeProfile`, each volatility field is `INSUFFICIENT_HISTORY` exactly when its minimum-history rule fails; the short window is the last ten dates of `profile_dates`, or all of them if fewer, and gaps use up dates

#### Status and reasons

Degraded dates are dates with a `DEGRADED` point. Missing dates are window dates with no point.

| Object | Status, first match applies |
| --- | --- |
| History | `DEGRADED` with any degraded date; `PARTIAL` with any missing date; otherwise `OK` |
| Summary or profile | `DEGRADED` with any degraded or missing date; `MISSING_COMPARE` with no comparison date; otherwise `OK` |

A missing comparison observation is also a missing window date, so the existing precedence gives `DEGRADED`. `MISSING_HISTORY` cannot occur, because the anchor observation exists.

`status_reasons` must match exactly, in the order below. Each reason is the code, a colon and its ISO dates in calendar order separated by commas without spaces. Codes with no dates are omitted, and a clean result has no reasons.

- History: `DEGRADED_DATES`, then `MISSING_DATES`.
- Summary or profile: `CURRENT_POINT_DEGRADED` on the anchor if it is degraded, then the comparison reasons below, then `DEGRADED_HISTORY_DATES`, then `MISSING_HISTORY_DATES`.

| Comparison | Accepted comparison reasons |
| --- | --- |
| No comparison date | `NO_PRIOR_BUSINESS_DAY` on the anchor |
| `OK` point | None |
| Degraded point | `COMPARE_POINT_DEGRADED` on the comparison date |
| No point, snapshot absent | `COMPARE_SNAPSHOT_NOT_FOUND` on the comparison date |
| No point, clean snapshot without the row | `COMPARE_NODE_MEASURE_NOT_FOUND` on the comparison date |
| No point, degraded snapshot without the row | `COMPARE_POINT_DEGRADED`, then `COMPARE_NODE_MEASURE_NOT_FOUND`, both on the comparison date |

The saved pair cannot show which of the last three is true. Exactly one of them must be recorded.

### Saved agreement across targets: `validate_saved_profile_sources`

The caller first passes each pair to `validate_saved_profile_history`. This function does not repeat those checks. It treats all pairs as evidence from one pack and requires:

- one `data_version` and one `service_version` across all summaries
- one snapshot ID for each observed date, and one date for each snapshot ID, across all histories
- no contradiction about a snapshot's existence: a date reported as `COMPARE_SNAPSHOT_NOT_FOUND` has no point in any history and is not reported as `COMPARE_NODE_MEASURE_NOT_FOUND`
- no contradiction about a snapshot's quality, using the inferences below

| Evidence for a date | Snapshot quality it proves |
| --- | --- |
| An `OK` point | Clean |
| `COMPARE_NODE_MEASURE_NOT_FOUND` without `COMPARE_POINT_DEGRADED` | Clean |
| `COMPARE_NODE_MEASURE_NOT_FOUND` with `COMPARE_POINT_DEGRADED` | Degraded |
| A degraded point | Nothing, because the defect may be in that row only |
| Any other gap | Nothing about existence or quality |

An empty tuple, a single pair, identical repeated pairs and scopes with different gaps are accepted. The result does not depend on the order of the pairs.

### Out of scope for this section

- live data access, persistence or a file format for saved results
- new statistics, thresholds, statuses, reason codes or telemetry events
- changes to the calculation or behaviour of the four existing operations
- walker, orchestrator or UI changes, including any wording or action based on these checks

### What these checks do not prove

- **Authenticity:** the saved checks show consistency, not origin. A result altered consistently passes. Only a replay with the original pinned pack can confirm the source.
- **Calendar:** the saved checks cannot show that `profile_dates` are true business dates, or that a short window reflects a short calendar.
- **Statistics:** the saved checks do not confirm the recorded mean, deviation or volatility classification beyond the rules above.
- **Raw input:** the validators receive typed models. They cannot detect a delta that was absent from stored JSON and filled in by the model, or a Boolean count converted to an integer. A consumer that needs this checks the raw data first.
- **Display names:** `node_name` is not part of row lookup and is not compared with the pack.
- **Repeated scopes:** `validate_saved_profile_sources` does not compare values between pairs for the same scope. The workflow that allows repeated targets owns that rule.
- **Methodology:** the rolling statistics describe the dispersion of the reported VaR or ES level. They are not market volatility. Agreement does not show that the reported number is correct, that a move is genuine or what caused it.

## Business rules

1. Current value is mandatory for a valid summary.
2. Comparison is optional unless explicitly required.
3. For `RiskDelta`, `RiskSummary`, and `RiskChangeProfile`, first-order delta fields must conform to `Delta field semantics (normative)`, including null and zero handling.
4. Rolling statistics must use only available valid points.
5. History must be ordered ascending by date.
6. Hierarchy references must be exact and typed.
7. This service does not aggregate from raw trades on demand in v1 unless already present in canonical store.
8. No narrative text in outputs.
9. First-order change and second-order volatility must be treated as distinct concepts.
10. A small delta does not imply low risk if rolling volatility is elevated.
11. Volatility metrics must be computed only from valid historical points within the pinned scope and snapshot context.
12. Volatility interpretation must be deterministic and rule-based in v1, with no narrative or heuristic LLM logic.
13. `volatility_regime` must be derived deterministically from the normalized `volatility_ratio` defined in the volatility policy.
14. `volatility_change_flag` must be derived deterministically from the `dispersion_change_ratio` defined in the volatility policy.
15. Exact volatility thresholds, window lengths, anchor semantics, inclusivity, and minimum-history gates are part of the governed volatility policy and must be versioned.

## Degraded and error cases

### Case: invalid as-of-date request

Result:

- typed request validation failure
- no `RiskDelta`, `RiskSummary`, or `RiskChangeProfile` is returned
- examples include invalid explicit `compare_to_date`, invalid or blank `snapshot_id`, unsupported `lookback_window` or `require_complete` usage for the operation, and any other request that fails typed-contract or canonical business-day validation

### Case: invalid history date range

Result:

- typed request validation failure
- no `RiskHistorySeries` is returned

### Case: invalid source pack

Result:

- `ValueError` when the pack is loaded or the `FixtureIndex` is built
- no lookup, output object, or `ServiceError` is produced

### Case: non-finite returned number

Result:

- `ValueError` from the operation whose returned field or sample standard deviation is not finite
- no `RiskDelta`, `RiskSummary`, `RiskChangeProfile`, or `ServiceError` is returned

### Case: current point missing

Result:

- for `get_risk_delta`, `get_risk_summary`, and `get_risk_change_profile`, no object is returned when the current point is missing
- typed service error `MISSING_SNAPSHOT` when the requested current snapshot cannot be found
- typed service error `MISSING_NODE` when the current snapshot exists but the scoped node cannot be resolved for the requested `as_of_date`
- no fabricated values

This rule applies because `RiskDelta`, `RiskSummary`, and `RiskChangeProfile` all require current-value and replay/version metadata that cannot be populated honestly when the current scoped point is absent.

### Case: compare point missing

Result:

- for `get_risk_delta`, `get_risk_summary`, and `get_risk_change_profile`, current value returned when the current point exists
- prior and deltas null
- `status = MISSING_COMPARE`

### Case: insufficient history

Result:

- current `RiskSummary` or `RiskChangeProfile` still returned if the current point exists
- rolling fields calculated from available points with explicit minimum thresholds:
  - mean/min/max require at least 1 point
  - std requires at least 2 points
- `status = MISSING_HISTORY`

### Case: history snapshot missing

Result:

- `status = MISSING_SNAPSHOT`
- `points = []`

### Case: history node missing

Result:

- `status = MISSING_NODE`
- `points = []`

`MISSING_NODE` means the requested scoped node and measure cannot be resolved anywhere in the pinned dataset context for the history request.

### Case: no history points in requested range

Result:

- `status = MISSING_HISTORY`
- `points = []`

`MISSING_HISTORY` means the requested scoped node and measure resolve in the pinned dataset context, but zero returnable points fall within the inclusive requested range.

This status is reachable in v1 when the node exists elsewhere in the pinned dataset context but has no returnable points inside the requested date range.

### Case: sparse history points in requested range

Result:

- available valid points returned in ascending date order
- `status = PARTIAL`

### Case: degraded history rows in requested range

Result:

- available points returned in ascending date order
- `status = DEGRADED`
- include reason codes for degraded dates or snapshots

### Case: `require_complete=true` for history retrieval

Result:

- any history result that would otherwise be `PARTIAL` must return `status = DEGRADED`
- available ordered points may still be returned

### Case: unsupported measure

Result:

- for `get_risk_delta`, `get_risk_summary`, and `get_risk_change_profile`, typed service error `UNSUPPORTED_MEASURE` for a supported request shape that asks for a measure outside the governed operation contract
- for `get_risk_history`, `UNSUPPORTED_MEASURE` remains an operation status on `RiskHistorySeries` exactly as defined in the history-status model above
- typed request validation failure only when the request itself is structurally invalid

### Case: partial snapshot

Result:

- when the current scoped point exists and required object fields can still be populated honestly, return the typed object with `status = DEGRADED`
- include reason codes

## Replay requirements

- service must support replay by `snapshot_id`
- same input plus same snapshot must yield same output
- fixtures must pin expected outputs
- replay output must not depend on wall-clock execution time
- if `generated_at` is included, it must be deterministic for a given `snapshot_id` and derived from snapshot metadata or another pinned source
- the v1 volatility policy ruleset identifier is `VOLATILITY_RULES_V1`
- v1 does not allow runtime overrides for volatility thresholds, window lengths, anchor semantics, inclusivity, or minimum-history rules
- for v1, the effective volatility-policy version is carried by `service_version`
- any change to volatility bands, window lengths, business-day basis, anchor semantics, inclusivity, or minimum-history rules requires a `service_version` bump and replay-fixture refresh
- the validation in `Numeric fixture rows` does not require a `service_version` bump or replay-fixture refresh: it changes no calculation rule, and every input accepted under it yields unchanged results
- the constant, dates and checks in `Profile window and history validation` do not require a `service_version` bump or replay-fixture refresh: they add public names, and the results, statuses, reasons and events of the four existing operations stay unchanged
- ADR-003 application for this v1 service slice is approved as follows: each output contract retains the replay/version metadata explicitly defined in its field list, but the service must not invent module-local evidence or trace fields
- explicit typed evidence-reference and trace-context fields are deferred until a dedicated shared-contract slice defines the canonical repo-wide objects for them
- until then, replayability and auditability for this service are satisfied by pinned request context in replay fixtures and replay test artifacts, plus the replay/version metadata already defined on each output contract
- pinned request context means the fully resolved request values that affect deterministic output
- the minimum pinned request-context elements for this service are:
  - operation variant invoked (`get_risk_summary`, `get_risk_delta`, `get_risk_history`, or `get_risk_change_profile`)
  - `node_ref`
  - `as_of_date`
  - `measure_type`
  - explicit `compare_to_date`, or the resolved comparison date after service defaulting
  - `lookback_window` when relevant
  - history range bounds when relevant
  - `require_complete`
  - `snapshot_id` when provided
- for volatility-aware outputs, replay fixtures and replay tests must pin the effective window policy explicitly:
  - `baseline_window = 60`
  - `short_window = 10`
  - business-day basis
  - inclusive anchor on `as_of_date`
- for `get_risk_history`, pinned request context must include `start_date`, `end_date`, `require_complete`, and `snapshot_id` when provided
- for `get_risk_history`, when `snapshot_id` is provided, it is the anchor snapshot for the request and must remain explicit in replay fixtures and replay test artifacts
- this deferral does not expand `RiskHistoryPoint` or `RiskHistorySeries` metadata beyond the fields explicitly listed in their v1 contracts
- `status_reasons` must not be used as a substitute for structured evidence references

## Logging and evidence

- typed outputs and replay artifacts remain the canonical evidence surfaces for this service
- logs may mirror request, status, and replay context, but logs must not replace replay artifacts or typed evidence/replay metadata
- minimum structured logging should include:
  - request or correlation id (when a stable id exists at the service boundary; until then this element is deferred and must not be invented ad hoc in the module)
  - operation variant
  - `node_ref`
  - `measure_type`
  - `as_of_date`, or `start_date` and `end_date` for history retrieval
  - `compare_to_date` when relevant
  - resolved `lookback_window` when relevant
  - `snapshot_id` when provided
  - returned `status`
  - `history_points_used` when relevant
  - duration
- **Implementation (WI-1.1.11):** the four service operations emit one structured operation event at return through `src.shared.telemetry`, aligned with `docs/shared_infra/telemetry.md`. Status-to-log-level mapping and payload discipline (explicit `None`, no fixture leakage) are owned by shared telemetry helpers, not reimplemented inside `risk_analytics`. Code under `src/` must not import `agent_runtime` for logging. For this service slice, operation payloads use the PRD minimum field set only (`include_trace_context=False` on emission) so logs do not add OpenTelemetry trace keys as a parallel evidence surface.

## Acceptance criteria

### Functional

- returns valid VaR summary for supported node/date
- returns valid ES summary for supported node/date
- supports explicit compare date
- defaults compare date to previous business day
- supports history retrieval
- returns explicit statuses for missing or degraded conditions
- supports retrieval for both `TOP_OF_HOUSE` and `LEGAL_ENTITY` scopes
- returns distinct results for the same logical node under different legal entities when underlying data differs
- does not silently collapse legal-entity-scoped requests into top-of-house results
- supports volatility-aware change retrieval in addition to simple delta retrieval

### Data-contract

- all outputs conform to typed schemas
- nullability rules are explicit and tested
- no consumer needs to infer missingness from absent keys
- `NodeRef` includes explicit scope semantics
- first-order and second-order change outputs are distinct and typed
- source observations, snapshot quality flags, replay identifiers, and returned numbers conform to `Numeric fixture rows`
- the five public names in `Profile window and history validation` have the stated signatures and are exported from `src.modules.risk_analytics`

### Architecture

- no agent logic
- no UI logic
- no orchestration logic
- no free-text search or fuzzy node resolution
- read-only deterministic service

### Replay validation

- same snapshot returns same result
- replay fixtures pass consistently
- volatility flags are replay-stable for a pinned snapshot

### Profile window and history validation

- `PROFILE_WINDOW_DAYS` is 60, and `get_profile_dates` returns the window used by `get_risk_change_profile`
- for every default summary or profile that the service returns, the live check and the saved check accept it with its matching history, both directly and after a JSON round trip
- each rule for live agreement, saved agreement and agreement across targets has at least one rejection test that raises `ValueError`
- the saved checks run without a fixture index, and no function in that section emits an event
- existing outputs, replay fixtures and `service_version` values are unchanged

## Test cases

### Positive

- valid `get_risk_summary` retrieval with default `lookback_window`
- valid `get_risk_delta` retrieval for an explicit compare date
- valid `get_risk_delta` retrieval with compare date defaulting applied deterministically
- valid `get_risk_change_profile` retrieval with default `lookback_window`
- valid `get_risk_history` retrieval over an explicit inclusive date range

### Negative

- unsupported measure
- missing snapshot
- missing node
- each row and `RiskHistoryPoint` status other than `OK` or `DEGRADED`
- non-finite, Boolean, string, and null values for fixture rows and `RiskHistoryPoint.value`
- non-Boolean `is_degraded` in the schema and loader
- whitespace-only replay identifiers on every surface listed in `Replay identifiers`
- `FixtureIndex` construction from a typed pack containing an unchecked invalid nested copy
- overflowing `delta_abs`, `delta_pct`, and sample standard deviation, each raising rather than returning null
- `get_profile_dates` with an anchor outside the calendar
- live check: wrong snapshot, version, count, comparison date, rolling field or volatility classification; omitted, repeated, relabelled or altered points; results from an explicit different comparison date or, with gaps, `require_complete=True`
- saved check: invalid `profile_dates` or dates that disagree with the stored history, mismatched scope, name, version or `generated_at`, and a delta changed within the standalone model tolerance
- saved check: non-finite numbers in unchecked copies, including `rolling_std` and an interior history value
- saved check: each rolling-field and volatility-availability rule, and reasons that are missing, extra, reordered, misdated or conflicting
- source check, in both pair orders: conflicting snapshot IDs, dates, versions, snapshot existence or snapshot quality

### Edge

- prior value equals zero
- prior value is negative (percentage denominator uses `abs(previous_value)`)
- sparse history in requested range
- degraded snapshot rows
- degraded row or snapshot in each of the current, comparison, and history positions
- finite integer and floating-point `RiskHistoryPoint.value` inputs
- explicit `lookback_window` overriding the default
- profile window at 1 date, fewer than 60 dates, exactly 60 dates and a longer calendar, with calendar gaps, missing snapshots and missing rows
- saved check with zero, one and two `OK` points, constant values, and ranges of five and six times the smallest positive binary64 value
- missing comparison observation with each of its three accepted explanations
- short-window minimum history where gaps use up dates
- source check with an empty tuple, repeated pairs, different scoped gaps, and a row-only defect beside a clean point

### Replay cases

- same pinned snapshot and same resolved request context reproduce the same result
- replay fixtures pin default and explicit `lookback_window` behavior deterministically
- repeated `get_profile_dates` calls on the same index return the same dates

## Minimal fixture pack

Create a small synthetic dataset with:

- 1 firm
- 2 divisions
- 3 desks
- 2 books per desk
- 5 business dates minimum
- VaR and ES values
- at least one:
  - missing compare point
  - zero prior value
  - partial snapshot case
- at least 2 legal entities
- at least one node present in multiple legal entities with different values
- at least one case with modest delta but elevated rolling volatility
- at least one case with large delta but stable volatility context

## Work item decomposition

Implementation sequencing is governed by the active `work_items/` canon rather than a duplicated decomposition appendix in this PRD.

For v1, the governed slices cover:

- schemas and enums
- deterministic fixtures
- history retrieval
- first-order core retrieval
- rolling statistics and replay
- business-day resolution
- risk observation validation
- profile window and history validation, which depends on risk observation validation; its tests build their own packs and do not depend on consumer fixtures

## Decisions taken for v1

- v1 continues to support VaR measures; for ES, v1 supports `ES_97_5` only, and stressed ES is out of scope
- firm-level and division-level rows are read directly from the canonical store in v1
- base reporting currency is hard-wired in v1
- `get_risk_delta` returns a dedicated `RiskDelta` schema
- `NodeRef` is scope-aware and supports both `TOP_OF_HOUSE` and `LEGAL_ENTITY`
- volatility-aware change is represented via `RiskChangeProfile`

## Reviewer checklist

- verify contract fidelity for `get_risk_summary`, `get_risk_delta`, `get_risk_history`, and `get_risk_change_profile`
- verify default `lookback_window` semantics, including unit, anchor, inclusivity, and explicit override behavior
- verify degraded and missing status behavior remains explicit and typed
- verify replay/version metadata is preserved without inventing ad hoc evidence or trace fields
- verify no hidden aggregation logic or scope collapse is introduced
- verify the history checks reuse the service's calculation rules, emit no events and claim nothing listed under `What these checks do not prove`

## Open questions

- none for current v1 implementation planning
