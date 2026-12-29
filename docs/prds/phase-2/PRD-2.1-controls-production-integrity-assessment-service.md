# PRD-2.1: Controls and Production Integrity Assessment Service

## Header

- **PRD ID:** PRD-2.1
- **Title:** Controls and Production Integrity Assessment Service
- **Phase:** Phase 2
- **Status:** Ready for implementation
- **Module:** Controls & Production Integrity
- **Type:** Deterministic service
- **Primary owner:** Technical Owner, Controls & Production Integrity
- **Business owner:** Market Risk Controls Owner
- **Control owner:** Risk Data / Production Controls Owner
- **Related components:** Data Controller Walker, Daily Risk Investigation orchestrator, Risk Analytics module
- **Dependencies:** PRD-1.1-v2, ADR-001, ADR-002, ADR-003, ADR-004

## Purpose

Provide the canonical deterministic service that answers one operationally critical question before deeper interpretation proceeds:

- can the observed risk signal be trusted enough for downstream investigation?

This service supports the operating-model step "confirm the data is trustworthy enough" before walkers or orchestrators attempt market, control, or governance interpretation.

## Why this is the Phase 2 slice

Phase 1 established typed, replayable risk facts for one node, measure, and date. The next highest-value governed step is not more narrative or orchestration. It is trust gating.

This slice is chosen first within Phase 2 because it:

- directly gates downstream investigation quality
- reuses the Phase 1 target identity, snapshot pinning, and shared error-envelope conventions
- supports the Data Controller Walker charter without letting the walker invent canonical trust logic
- stays narrower and more implementation-ready than a first FRTB / PLA control slice, which would require additional regulatory-control semantics in the same pass

FRTB / PLA controls remain part of the broader Phase 2 roadmap, but they are explicitly out of scope for this PRD and should be handled as a later Phase 2 PRD.

## Supported process context

This PRD supports:

- daily risk monitoring
- investigation of risk changes
- controls and production-integrity screening before explanation

It does not provide governance sign-off, remediation, or regulatory-capital interpretation.

## In scope

- deterministic trust assessment for one `node_ref`, `measure_type`, and `as_of_date`
- reuse of Phase 1 hierarchy and snapshot context semantics
- assessment of required control dimensions:
  - freshness
  - completeness
  - lineage
  - reconciliation
  - publication readiness
- explicit trust-state classification for downstream consumption
- explicit false-signal-risk classification
- typed check-level results with reason codes and evidence references
- replay by pinned `snapshot_id`
- fixture-driven implementation and replay tests

## Out of scope

- FRTB PLA, HPL, RTPL, backtesting, or desk regulatory status
- market-risk methodology explain or contributor decomposition
- remediation workflow, approvals, or incident ticket lifecycle
- free-form narrative generation
- direct ingestion from raw operational systems in v1
- batch ranking across many nodes
- historical trend analysis of trust-state over time
- UI rendering
- walker logic
- orchestrator routing logic
- any redesign of Phase 1 risk-summary contracts or status vocabulary

## Users and consumers

Primary consumers:

- Data Controller Walker
- Daily Risk Investigation orchestrator
- Governance / Reporting Walker

Secondary consumers:

- analyst review UI
- replay harness
- deterministic fixtures and tests

Human users influenced by this output:

- market risk managers deciding whether deeper investigation is safe
- production control owners deciding whether a case is operationally contaminated

## Core principles

- deterministic trust logic, not walker judgment
- one canonical trust answer per target and snapshot context
- explicit degraded and unresolved states
- no free-text evidence substitution
- replayable by pinned snapshot and resolved request context
- trust-state is distinct from risk magnitude or risk explanation

## Canonical concepts

### Target alignment

The assessment target uses the same typed `node_ref` and `measure_type` concepts established by PRD-1.1.

The service does not create a new free-text target identity model.

### Control normalization boundary

This service consumes canonical normalized control records. It does not derive trust directly from raw timestamps, row counts, or external-system payloads in v1.

Upstream control feeds must already normalize each required check into a deterministic check record.

For check types whose upstream determination depends on business-day semantics, including `FRESHNESS` and `PUBLICATION_READINESS`, the normalized control record must already reflect the shared business-day primitive governed by ADR-004. This service must not implement independent business-day or holiday logic.

Fixture and replay artifacts must pin the calendar basis used to produce those normalized check records.

### Normalized control record prerequisite contract

This PRD does not scope raw operational-feed normalization work, but it does require one canonical upstream normalized record shape per required check.

For v1, the service assumes exactly one uniqueness-resolved normalized control record per:

- `node_ref`
- `measure_type`
- `as_of_date`
- resolved `snapshot_id`
- `check_type`

Minimum required fields on each normalized control record are:

- `node_ref`
- `measure_type`
- `as_of_date`
- `snapshot_id`
- `check_type`
- `check_state`
- `reason_codes`
- `evidence_refs`
- `is_row_degraded`

If upstream data produces duplicate rows for the same uniqueness key, that is a normalization defect outside this service. This service must not invent a deduplication or winner-selection policy.

### Control input validation

Contradictory or incomplete control input must be rejected before any assessment is built. Every rejection in this section is a `ValueError` (a Pydantic `ValidationError` qualifies), never a `ServiceError`.

| Rule | Applies to |
| --- | --- |
| `reason_codes`, `evidence_refs` and `is_row_degraded` must be present in every serialized check, even when empty or `false`. | Fixture schema, and serialized rows given to the pack model or the file loader |
| `reason_codes` and `evidence_refs` must be lists (or tuples in Python input). Null and bare strings are rejected. | Fixture schema, pack model, file loader and typed constructors |
| `is_row_degraded` must be a Boolean. Null, `0` and `"false"` are rejected, not coerced. | Fixture schema, pack model, file loader and typed constructor |
| A `PASS` with `is_row_degraded = true` is rejected, because a pass cannot carry the required `CONTROL_ROW_DEGRADED` reason. | Fixture schema and `NormalizedControlRecord` |
| A row containing `CONTROL_ROW_DEGRADED` in `reason_codes` must have `is_row_degraded = true`. Reject a false flag even when other reasons are present. | Fixture schema, `NormalizedControlRecord`, pack model, file loader and index revalidation |
| The `ControlCheckResult` reason and evidence rules, and business rule 11, apply in full. | Fixture schema, `NormalizedControlRecord` and `ControlCheckResult` |
| `service_version`, `data_version`, `calendar_basis` and each snapshot and row `snapshot_id` must contain a non-whitespace character. | Fixture schema, pack model and file loader |
| `service_version`, `data_version` and each snapshot and row `snapshot_id` are exact replay identifiers. Leading or trailing whitespace is rejected, not stripped. | Fixture schema, and serialized input given to the pack model or the file loader |
| The complete typed pack is revalidated, without coercion, when the index is built. A pack that fails, or whose values would change under validation, is rejected before any lookup. This covers typed copies that bypassed construction-time validation. | `ControlsIntegrityFixtureIndex` constructor and `build_index()` |

On 2026-12-29 the repository owner wrote “yes reject contradictory control rows”. The PM reads “reject contradictory control rows” as the one-way rule above. An otherwise valid degraded row may omit `CONTROL_ROW_DEGRADED`. The service then adds it to the check result.

Direct construction of a typed `NormalizedControlRecord` keeps its defaults: empty `reason_codes`, empty `evidence_refs` and `is_row_degraded = false`. The explicit-field rule applies to serialized rows only. Typed `NormalizedControlRecord` and `IntegrityAssessment` constructors also keep their existing whitespace stripping, so the identifiers they hold are already exact.

Duplicate or unsorted `reason_codes` in otherwise valid serialized or constructor input are normalized, not rejected.

The fixture schema is a parallel contract artifact. The file loader enforces these rules through the typed models and does not need to run the schema.

### Required check set

Every returned assessment is defined over exactly these check types:

- `FRESHNESS`
- `COMPLETENESS`
- `LINEAGE`
- `RECONCILIATION`
- `PUBLICATION_READINESS`

No other check type may be treated as required in v1.

### Trust state

Allowed values:

- `TRUSTED`
- `CAUTION`
- `BLOCKED`
- `UNRESOLVED`

### False-signal risk

Allowed values:

- `LOW`
- `MEDIUM`
- `HIGH`
- `UNKNOWN`

### Check state

Allowed values for each normalized control check:

- `PASS`
- `WARN`
- `FAIL`
- `UNKNOWN`

### Reason-code vocabulary

Reason-code lists in v1 are a closed governed set. They must be deduplicated and sorted ascending lexicographically by the full reason-code string.

Allowed v1 reason codes are:

- `CHECK_RESULT_MISSING`
- `CONTROL_ROW_DEGRADED`
- `EVIDENCE_REF_MISSING`
- `FRESHNESS_WARN`
- `FRESHNESS_FAIL`
- `COMPLETENESS_WARN`
- `COMPLETENESS_FAIL`
- `LINEAGE_WARN`
- `LINEAGE_FAIL`
- `RECONCILIATION_WARN`
- `RECONCILIATION_FAIL`
- `PUBLICATION_READINESS_WARN`
- `PUBLICATION_READINESS_FAIL`

`PASS` check results carry no reason codes in v1. Any future addition to this vocabulary requires a PRD update and `service_version` bump.

### Assessment status

Allowed values:

- `OK`
- `DEGRADED`

`assessment_status` describes the integrity of the returned assessment object itself. It does not replace `trust_state`.

## Inputs

### Required inputs

- `node_ref`
- `measure_type`
- `as_of_date`

### Optional inputs

- `snapshot_id`

### Input rules

- `node_ref` must use the Phase 1 typed hierarchy address and scope semantics unchanged
- `measure_type` must use the Phase 1 supported measure enum unchanged
- all Phase 1 `MeasureType` values are in scope for this service unchanged; `measure_type` remains part of canonical request identity and must not introduce a new service-specific filtering model; a structurally invalid `measure_type` value is a typed request validation failure, not a named service error; `UNSUPPORTED_MEASURE` is not applicable to this service in v1
- if `snapshot_id` is provided, it must be non-empty and must resolve to a snapshot whose `as_of_date` equals `as_of_date`
- if `snapshot_id` is omitted, the service resolves the canonical snapshot for `as_of_date`
- control records must be resolved in the same pinned snapshot context as the risk target
- the service must not silently fall back from a pinned `snapshot_id` to latest-available behavior

## Outputs

### Primary output: `IntegrityAssessment`

Fields:

- `node_ref`
- `node_level`
- `hierarchy_scope`
- `legal_entity_id`
- `measure_type`
- `as_of_date`
- `trust_state`
- `false_signal_risk`
- `assessment_status`
- `blocking_reason_codes`
- `cautionary_reason_codes`
- `check_results`
- `snapshot_id`
- `data_version`
- `service_version`
- `generated_at`

### Nested output: `ControlCheckResult`

Fields:

- `check_type`
- `check_state`
- `reason_codes`
- `evidence_refs`

### Nested output: `EvidenceRef`

Fields:

- `evidence_type`
- `evidence_id`
- `source_as_of_date`
- `snapshot_id`

`EvidenceRef` is a typed nested object in this PRD so the service can satisfy ADR-003 without using prose-only evidence. A repo-wide shared evidence object is still a cross-module gap and is called out explicitly below.

## Canonical schemas

### `IntegrityAssessment`

Validation rules:

- `node_level`, `hierarchy_scope`, and `legal_entity_id` must mirror `node_ref` exactly, following the Phase 1 convention
- if `hierarchy_scope = TOP_OF_HOUSE`, `legal_entity_id` must be null
- if `hierarchy_scope = LEGAL_ENTITY`, `legal_entity_id` is required and must be non-empty
- `blocking_reason_codes` and `cautionary_reason_codes` must be tuples of stable machine-readable reason codes, not prose paragraphs
- `blocking_reason_codes` and `cautionary_reason_codes` must be deduplicated and lexicographically ordered ascending
- `check_results` must contain exactly one result for each required check type
- `check_results` must be returned in required-check order: `FRESHNESS`, `COMPLETENESS`, `LINEAGE`, `RECONCILIATION`, `PUBLICATION_READINESS`
- `snapshot_id`, `data_version`, and `service_version` must be non-empty
- `generated_at` must be deterministic for a pinned snapshot context and derived from snapshot metadata or another pinned source

### `ControlCheckResult`

Validation rules:

- `check_type` must be unique within one `IntegrityAssessment`
- `reason_codes` must be empty when `check_state = PASS`
- `reason_codes` must contain at least one code when `check_state` is `WARN`, `FAIL` or `UNKNOWN`, even when evidence is present
- each reason code must be permitted for the `check_type` and `check_state` under business rule 11
- `reason_codes` must be deduplicated and lexicographically ordered ascending
- `evidence_refs` must be empty when `check_state = PASS`
- `evidence_refs` must contain at least one reference when `check_state` is `WARN` or `FAIL`, unless `reason_codes` includes `EVIDENCE_REF_MISSING`
- `evidence_refs` may be empty when `check_state = UNKNOWN` only if `reason_codes` includes `CHECK_RESULT_MISSING` or `EVIDENCE_REF_MISSING`

### `EvidenceRef`

Validation rules:

- `evidence_type` and `evidence_id` must be non-empty
- `snapshot_id` must be present when the evidence is snapshot-scoped
- `source_as_of_date`, when present, must be on or before the `as_of_date` of the containing `IntegrityAssessment`

## Interfaces / APIs

### `get_integrity_assessment`

Purpose:
Return one deterministic trust assessment for a single target in a pinned snapshot context.

Inputs:

- `node_ref`
- `measure_type`
- `as_of_date`
- `snapshot_id=None`

Returns:

- `IntegrityAssessment` when the current target and enough normalized control context exist to populate the object honestly
- typed service error `MISSING_SNAPSHOT` when the pinned or resolved current snapshot cannot be found
- typed service error `MISSING_NODE` when the scoped node cannot be resolved in the pinned dataset context
- typed service error `MISSING_CONTROL_CONTEXT` when no required control records can be resolved for the pinned target and snapshot context
- typed request validation failure for invalid request inputs

Interface rules:

- read-only deterministic service only
- no free-text search or fuzzy node resolution
- no current-value risk recomputation inside this service
- no hidden fallback from missing control context to `TRUSTED`

### `validate_assessment`

Purpose:
Check that an existing `IntegrityAssessment` does not contradict its own checks or, when an index is supplied, its pinned source records.

Signature, exported from the public `controls_integrity` package:

`validate_assessment(assessment: IntegrityAssessment, *, controls_fixture_index: ControlsIntegrityFixtureIndex | None = None) -> None`

Returns `None` when consistent. Every contradiction or mismatch raises `ValueError`, never a `ServiceError`.

The caller must supply a contract-valid `IntegrityAssessment`. Load saved data through the typed model first. This function does not repeat the model's field validation.

Always require:

- the five required checks in canonical order
- no evidence reference with a `source_as_of_date` after the assessment `as_of_date`
- `trust_state`, `false_signal_risk`, `blocking_reason_codes` and `cautionary_reason_codes` exactly as business rules 4, 5, 9 and 10 derive them from the checks
- `generated_at` equal to the service's deterministic v1 value, 18:00 UTC on `as_of_date`

Without an index, require `assessment_status = DEGRADED` if any check is `UNKNOWN` or carries `EVIDENCE_REF_MISSING` or `CONTROL_ROW_DEGRADED`. Otherwise require `OK`.

A saved check has no source flag, but a valid row can supply `CONTROL_ROW_DEGRADED` only when flagged, and the service adds the code to every flagged row that omits it. The code therefore establishes degradation even when all checks are resolved and evidence is complete.

With an index, also require:

- the exact pinned `snapshot_id`, resolving to a snapshot for the same `as_of_date`
- `service_version` and `data_version` equal to those of the indexed pack
- at least one control record for the exact `node_ref`, `measure_type`, date and snapshot
- check results equal to those the service derives from the pinned records, including missing-check, degraded-row and evidence-date handling
- `assessment_status` equal to the value derived from those checks and the source `is_row_degraded` flags

Interface rules:

- never resolve a default pack when the index is omitted
- never mutate the assessment, call `get_integrity_assessment` or emit a service operation event
- use the same derivation rules as `get_integrity_assessment`; do not maintain a second rule set
- the `get_integrity_assessment` signature, response shape and `ServiceError` vocabulary are unchanged

## Business rules

1. The service assesses trust for a target already identified by canonical scope and measure.
2. v1 trust logic uses only normalized control check records; raw operational-source interpretation is out of scope.
3. Every assessment must evaluate exactly the five required check types.
4. Trust-state precedence is:
   - any `FAIL` on a required check -> `BLOCKED`
   - otherwise any `UNKNOWN` on a required check -> `UNRESOLVED`
   - otherwise any `WARN` on a required check -> `CAUTION`
   - otherwise `TRUSTED`
5. False-signal-risk mapping is:
   - `BLOCKED` -> `HIGH`
   - `CAUTION` -> `MEDIUM`
   - `UNRESOLVED` -> `UNKNOWN`
   - `TRUSTED` -> `LOW`
6. `assessment_status = OK` only when all required check results are resolved in the pinned control context and every non-pass result carries required evidence references.
7. `assessment_status = DEGRADED` when the object is still returnable but any required check is `UNKNOWN`, any normalized control row is degraded, or any required evidence reference is missing.
8. Missing required check results must use `CHECK_RESULT_MISSING`. The service must include `CONTROL_ROW_DEGRADED` on the check result for each degraded normalized row, adding it if the row omits it. Missing required evidence references must include `EVIDENCE_REF_MISSING` on the affected check result.
9. `blocking_reason_codes` must be the deduplicated lexicographically ordered union of reason codes from all `FAIL` check results.
10. `cautionary_reason_codes` must be the deduplicated lexicographically ordered union of reason codes from all `WARN` and `UNKNOWN` check results.
11. Check-specific warning and failure outcomes must use only the governed check-specific codes from the v1 vocabulary above. Every code in a list must be permitted, so one valid code does not excuse another:
    - `<CHECK_TYPE>_WARN` and `<CHECK_TYPE>_FAIL` are permitted only on a check of that type in that state. For example, a `RECONCILIATION` failure must not carry `FRESHNESS_FAIL` or `RECONCILIATION_WARN`.
    - `UNKNOWN` must not carry any check-specific warning or failure code.
    - `CHECK_RESULT_MISSING` is permitted only on `UNKNOWN`.
    - `CONTROL_ROW_DEGRADED` is permitted on any non-pass check result. On a normalized input row it requires `is_row_degraded = true`. It satisfies the requirement for at least one reason, but cannot excuse missing evidence.
    - `EVIDENCE_REF_MISSING` is permitted on any non-pass state and satisfies the requirement for at least one reason. Only `EVIDENCE_REF_MISSING` permits empty evidence on `WARN` or `FAIL`.
12. This service does not determine market causality, remediation priority, or governance closure.

## Trust-state and assessment-status interaction

These fields answer different questions and must not be collapsed together.

| Scenario | trust_state | assessment_status | Required interpretation |
| --- | --- | --- | --- |
| all required checks pass | `TRUSTED` | `OK` | safe to interpret as operationally clean |
| one or more required checks warn, evidence complete, no degraded row | `CAUTION` | `OK` | interpretable with caveats |
| one or more required checks warn, but evidence is incomplete or a normalized row is degraded | `CAUTION` | `DEGRADED` | caveats apply and the returned object is itself degraded |
| one or more required checks fail, evidence complete, no degraded row | `BLOCKED` | `OK` | blocked because controls indicate the signal is not trustworthy enough |
| one or more required checks are unknown | `UNRESOLVED` | `DEGRADED` | returnable object, but trust cannot be resolved honestly |
| one or more required checks fail and required evidence is missing | `BLOCKED` | `DEGRADED` | controls still block interpretation, and the returned object is itself degraded |
| no control-context object can be formed at all | no object | no object | return typed service error, not an `IntegrityAssessment` |

## State model

This is a stateless read-only retrieval service.

There is no workflow state in scope. The only stateful context is the pinned snapshot and normalized control records retrieved for that request.

## Error handling and degraded cases

### Canonical service-error vocabulary

This PRD reuses the shared Phase 1 service-error envelope pattern.

For this service, the governed non-object error statuses are:

- `MISSING_SNAPSHOT`
- `MISSING_NODE`
- `MISSING_CONTROL_CONTEXT`

Returned-object `assessment_status` values remain `OK` and `DEGRADED` only.

### Case: invalid request

Result:

- typed request validation failure
- no `IntegrityAssessment` returned
- examples include blank `snapshot_id`, snapshot/date mismatch, or invalid `node_ref` scope semantics

### Case: invalid control input

Result:

- `ValueError` when the pack is validated, loaded or indexed, under "Control input validation"
- no index, no `IntegrityAssessment` and no `ServiceError`
- if the default pack is first loaded inside `get_integrity_assessment`, the `ValueError` propagates unchanged

### Case: current snapshot missing

Result:

- typed service error `MISSING_SNAPSHOT`
- no fabricated assessment object

### Case: target missing in pinned context

Result:

- typed service error `MISSING_NODE`
- no fabricated assessment object

This preserves the Phase 1 rule that the service must not claim a trustworthy target when the target itself cannot be resolved honestly.

### Case: all required control context missing

Result:

- typed service error `MISSING_CONTROL_CONTEXT`
- no fabricated assessment object

### Case: partial control context available

Result:

- return `IntegrityAssessment`
- any missing required check becomes `check_state = UNKNOWN`
- `trust_state = UNRESOLVED`, unless another check is `FAIL`, in which case business rule 4 gives `BLOCKED`
- `assessment_status = DEGRADED`
- include reason code `CHECK_RESULT_MISSING` on each missing check

### Case: degraded normalized control rows

Result:

- return `IntegrityAssessment`
- affected checks retain their normalized check state, source reason codes and usable evidence
- `assessment_status = DEGRADED`
- include `CONTROL_ROW_DEGRADED`, adding it when the source row omits it
- a degraded `PASS` or a row with `CONTROL_ROW_DEGRADED` and `is_row_degraded = false` is invalid control input and raises `ValueError` before assessment

### Case: evidence dated after the assessment

Result:

- return `IntegrityAssessment`
- omit each reference whose `source_as_of_date` is after `as_of_date`
- if a non-pass check had references and none remain, keep its state and add `EVIDENCE_REF_MISSING`
- `assessment_status = DEGRADED` whenever `EVIDENCE_REF_MISSING` is present

### Case: warning-only control issues

Result:

- return `IntegrityAssessment`
- `trust_state = CAUTION`
- `false_signal_risk = MEDIUM`
- `assessment_status = OK` when evidence requirements are satisfied and no degraded row exists
- `assessment_status = DEGRADED` when any required evidence reference is missing or any normalized row is degraded, even when no FAIL check is present

### Case: one or more failed required checks

Result:

- return `IntegrityAssessment`
- `trust_state = BLOCKED`
- `false_signal_risk = HIGH`
- `assessment_status = OK` when evidence requirements are satisfied and no degraded row exists

### Outcome precedence for `get_integrity_assessment`

When multiple conditions apply to a single request, the following precedence governs what is returned:

1. typed request validation failure
2. typed service error `MISSING_SNAPSHOT`
3. typed service error `MISSING_NODE`
4. typed service error `MISSING_CONTROL_CONTEXT`
5. in-object `DEGRADED`
6. in-object `OK`

A typed service error always takes precedence over a returned `IntegrityAssessment` object. Within returned objects, `DEGRADED` takes precedence over `OK`. Invalid control input raises `ValueError` before any step that needs the control index, so it precedes outcomes 2 to 6 and the snapshot/date mismatch check.

## Evidence, logging, and replay

### Reuse from Phase 1

This PRD reuses the following Phase 1 infrastructure patterns directly:

- typed Pydantic-based contracts from ADR-001
- shared service-error envelope from `src/shared`
- pinned snapshot replay behavior from ADR-002
- deterministic generated-at semantics tied to pinned snapshot context
- typed `NodeRef`, hierarchy-scope, and measure semantics from PRD-1.1

### New work in this PRD

This PRD adds:

- trust-state and control-check enums
- module-level integrity assessment contracts
- normalized control fixture pack aligned to risk snapshots
- deterministic trust-state aggregation rules

### Evidence requirements

- each `WARN` and `FAIL` check result must carry typed `evidence_refs` or explicitly record `EVIDENCE_REF_MISSING`, which degrades the assessment without changing the check's trust impact
- `status_reasons`-style prose substitution is forbidden for evidence
- replay artifacts must pin the resolved request context and the normalized control records used for the decision

### Logging requirements

Minimum structured logging should include:

- request or correlation id
- operation variant
- `node_ref`
- `measure_type`
- `as_of_date`
- `snapshot_id` when provided
- returned `trust_state`
- returned `assessment_status`
- count of failed, warned, and unknown checks
- duration

### Replay requirements

- service must support replay by `snapshot_id`
- same resolved request plus same normalized control records plus same snapshot must yield the same output
- replay-stable output requires required-check ordering for `check_results` and lexicographic ascending ordering for `reason_codes`, `blocking_reason_codes`, and `cautionary_reason_codes`
- replay output must not depend on wall-clock execution time
- any change to trust-state mapping, required check set, or evidence-field semantics requires a `service_version` bump and replay-fixture refresh
- rejecting invalid control input does not trigger that bump while every input that remains valid yields an identical assessment. The control input validation and `validate_assessment` rules in this PRD meet that condition, so v1 keeps its current `service_version` and fixture data
- externally saved packs and saved assessments that hold input these rules reject will raise `ValueError` under the same `service_version`. They must be corrected at source, not repaired or coerced on load

## Security and control constraints

- read-only deterministic service
- no direct mutation of control records
- no hidden policy overrides
- no inferred human sign-off or remediation decision
- no UI-specific formatting or suppression of caveats

## Acceptance criteria

### Functional

- returns `IntegrityAssessment` for a valid target with normalized control records
- returns `TRUSTED`, `CAUTION`, `BLOCKED`, and `UNRESOLVED` correctly according to the governed precedence rules
- returns `MISSING_SNAPSHOT`, `MISSING_NODE`, and `MISSING_CONTROL_CONTEXT` as typed service errors when applicable
- preserves exact target scope semantics from Phase 1

### Data-contract

- all outputs conform to typed schemas
- all five required checks are present exactly once in every returned object
- mirror fields remain consistent with `node_ref`
- evidence references remain typed objects, not prose strings
- every "Control input validation" rule is enforced at each boundary listed for it and raises `ValueError`
- `validate_assessment` accepts every assessment the service returns, with or without its source index, and rejects each contradiction listed for it with `ValueError`

### Architecture

- trust logic remains in `src/modules/`
- walkers consume the typed assessment rather than inventing canonical trust classification
- orchestrators use trust state for routing but do not own the rules
- UI does not recompute trust-state or hide caveats

### Replay

- same pinned snapshot and normalized control inputs reproduce the same assessment
- degraded and unresolved cases are replay-stable

## Test cases

### Positive

- all five required checks pass and the service returns `TRUSTED`
- one warning check with evidence returns `CAUTION`
- one failed check with evidence returns `BLOCKED`

### Negative

- missing snapshot
- missing node
- missing all control context
- each serialized explicit field omitted, null or coerced, through both the pack model and the file loader
- degraded `PASS`, `PASS` with reasons or evidence, and reasonless `WARN`, `FAIL` and `UNKNOWN` with evidence present
- `CONTROL_ROW_DEGRADED` with a false flag on `WARN`, `FAIL` or `UNKNOWN`, alone or with another valid reason, at every input boundary
- a saved check with `CONTROL_ROW_DEGRADED` and assessment status `OK`, even with complete evidence and no other cause of degradation, with and without an index
- reason codes with the wrong check type or state, including in mixed lists, in the schema and both typed models
- leading or trailing whitespace in `service_version`, `data_version`, a snapshot `snapshot_id` or a row `snapshot_id`, in the schema, pack model and file loader
- blank pack and snapshot identifiers, and malformed typed copies at index construction
- saved assessments with contradictory trust, risk, reasons, status, `generated_at` or evidence dates, and index mismatches in snapshot, versions, evidence or row degradation

### Edge

- one required check missing, producing `UNRESOLVED` and `DEGRADED`
- degraded normalized control row with a warning result, producing `CAUTION` and `DEGRADED`
- warning check with missing evidence reference, producing `CAUTION` and `DEGRADED`
- degraded failure retaining its source evidence and both reason codes through the pinned handoff
- `validate_assessment` in both modes without a default-pack lookup or service event
- same logical node in different legal entities returns distinct assessments when control records differ

### Replay

- same pinned snapshot reproduces the same trust outcome
- existing fixture assessments are unchanged by control input validation
- replay detects service-version change when trust precedence rules change

## Dependencies and sequencing

### Blocking dependencies

- PRD-1.1 risk-summary target identity and snapshot semantics must remain the source of truth
- shared error-envelope pattern in `src/shared` remains unchanged

### Downstream work unblocked by this PRD

- Data Controller Walker PRD implementation
- Daily Risk Investigation trust-gating stage
- governance outputs that need deterministic trust-state input

### Fixture needs

Create a small synthetic control fixture pack aligned to the Phase 1 risk fixture pack with:

- at least 2 legal entities
- at least 3 distinct nodes
- one all-pass case
- one warning case
- one blocking failure case
- one unresolved missing-check case
- one degraded control-row case

## Reuse and gap analysis

### Reuse from completed work

- reuse `NodeRef`, `MeasureType`, and hierarchy-scope semantics from Phase 1
- reuse shared service-error envelope and request-validation boundary pattern
- reuse snapshot pinning and replay conventions
- reuse deterministic fixture and replay-test approach

### New capability work

- new `controls_integrity` module package within existing `src/modules/`
- new contracts for trust-state, check-state, and integrity assessments
- new normalized control fixture index and retrieval logic
- new deterministic rule engine for trust aggregation

### Remaining gaps

- ADR-003 direction exists, but a repo-wide shared typed `EvidenceRef` object is still not implemented
- this PRD is deliberately bounded to module-level evidence objects so coding does not have to invent prose fields or redesign shared contracts
- FRTB / PLA desk-control semantics remain a separate later PRD and must not be folded into this slice

## Issue decomposition guidance

Implementation sequencing should decompose into `WI-2.1.x` items only. Do not reopen `WI-1.1.x`.

Recommended issue families:

- `WI-2.1.1` contracts and enums
  - add typed schemas and enums for trust-state, check-state, evidence refs, and integrity assessments
  - target area: `src/modules/` for the new `controls_integrity/contracts` package, `src/shared/` only if PM explicitly approves shared evidence-object extraction

- `WI-2.1.2` normalized control fixtures and fixture index
  - build replayable control fixture pack aligned to the Phase 1 snapshot and node identities
  - target area: `src/modules/` for the new `controls_integrity/fixtures` package, `fixtures/`, `tests/replay/`

- `WI-2.1.3` deterministic service implementation
  - implement `get_integrity_assessment` and rule precedence exactly as specified here
  - target area: `src/modules/` for the new `controls_integrity/service.py` implementation

- `WI-2.1.4` degraded, negative, and replay validation
  - add unit and replay coverage for missing, unresolved, degraded, and scope-differentiated cases
  - target area: `tests/unit/`, `tests/replay/`

- `WI-2.1.8` reject contradictory degradation claims after WI-2.1.7
  - enforce the one-way input rule and require consistent saved assessment status in the controls module
  - target the fixture schema, typed row and pack validation, service and controls unit tests

Sequencing constraints:

- contracts first
- fixtures before service logic finalization
- service before walker consumption
- do not start Data Controller Walker implementation until this deterministic service is stable

## Reviewer checklist

- verify the PRD keeps trust logic inside a deterministic module
- verify Phase 1 target and snapshot semantics are reused rather than redefined
- verify degraded and unresolved cases are explicit and reviewable
- verify evidence references remain typed and non-prose
- verify FRTB / PLA semantics have not leaked into this PRD

## Implementation boundary and decomposition notes

- this PRD covers only the deterministic controls-integrity service slice
- trust logic remains inside the deterministic module boundary and must not move into walkers or orchestrators
- existing shared contracts such as `NodeRef`, `MeasureType`, and the shared service-error envelope remain unchanged in this slice
- implementation work should decompose only into `WI-2.1.x` items
- FRTB / PLA controls remain out of scope for this PRD and belong in a later separate PRD or sub-phase item

## Open questions

- **ADR / shared-contract gap:** ADR-003 establishes the need for structured evidence references, but the repository does not yet have a repo-wide shared `EvidenceRef` object in `src/shared/`. This PRD is still implementable with a module-local nested `EvidenceRef`, but PM should decide whether `WI-2.1.1` includes a narrow shared-object extraction.
- **No further blocking methodology question:** This slice intentionally avoids FRTB / PLA methodology so no additional regulatory-methodology ADR is required for PRD-2.1 itself.
