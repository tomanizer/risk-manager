# WI-2.1.7

## Status

**CONDITIONALLY READY. Do not assign for coding yet.**

This item was planned against PRD-2.1 at spec commit `6bc2072`. That commit failed independent review and is being revised. It is not merged to `main`.

Before assignment:

1. The revised spec commit must pass independent review.
2. This work item must be rechecked against that commit, and the pending changes below resolved into acceptance criteria.
3. A human must merge the spec change, or approve carrying it in the same stack below the code change.

Expected spec changes, not yet part of this contract:

- Surrounding whitespace in version and snapshot identifiers is rejected, not only blank values.
- `CONTROL_ROW_DEGRADED` without `is_row_degraded = true` is rejected at intake. This is provisional until the controls owner confirms it. It affects the criteria marked "recheck" below.
- A note on externally saved packs.

## Linked PRD

`docs/prds/phase-2/PRD-2.1-controls-production-integrity-assessment-service.md`

Governing sections: "Control input validation", `ControlCheckResult`, `EvidenceRef`, `validate_assessment`, business rules 4 to 11, the invalid-input, missing-check, degraded-row and late-evidence cases, and the replay requirements.

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Impact: none. Reuse `EvidenceRef` and `emit_operation` unchanged. No migration or adoption-matrix change. `validate_assessment` emits no service operation event.

## Purpose

Reject contradictory or incomplete control input before an assessment is built, and let callers check that a saved `IntegrityAssessment` agrees with its own checks and, optionally, its pinned source records.

## Dependencies

Complete, in `work_items/done/`:

- WI-2.1.5-shared-normalized-control-check-semantics
- WI-2.1.6-shared-evidence-ref-extraction
- WI-5.1.2-stage-execution-end-to-end (used by the pinned handoff test)

Outstanding: the revised PRD-2.1 change described in Status.

## Scope

- Enforce the PRD control input rules in the fixture schema, pack model, file loader, typed constructors and index constructor.
- Export `validate_assessment(assessment, *, controls_fixture_index=None) -> None` from the `controls_integrity` package, using the same derivation helpers as `get_integrity_assessment`.
- Reuse the implementation in commits `30efc50`, `bbfdc83`, `446a2de`, `270738d` and `3caf13a`, in that order, without the work-item edit in `270738d`.
- Close the two code gaps and add the missing tests listed below.

### Code gaps in the reused commits

1. `evidence_refs` accepts sets, frozensets, deques, generators and dict views in `NormalizedControlRecord` and `ControlCheckResult`, and so in Python input to the pack model. The PRD allows only lists or tuples. `reason_codes` already rejects other containers.
2. A typed row copy whose `evidence_refs` is a frozenset raises `TypeError` when the index is built. The PRD requires `ValueError`.

## Target area

Exact write area. No other file may change:

- `fixtures/controls_integrity/normalized_controls_fixture_pack.schema.json`
- `src/modules/controls_integrity/__init__.py`
- `src/modules/controls_integrity/contracts/_check_state_semantics.py`
- `src/modules/controls_integrity/contracts/models.py`
- `src/modules/controls_integrity/fixtures/loader.py`
- `src/modules/controls_integrity/service.py`
- `tests/unit/modules/controls_integrity/test_control_input_validation.py` (new) <!-- drift-ignore -->
- `tests/unit/modules/controls_integrity/test_integrity_service.py`

The PM or review step that owns lifecycle updates moves this work item. The coder does not edit it.

## Out of scope

- Changes to the five check types, reason-code vocabulary, trust precedence or false-signal mapping
- Changes to `fixtures/controls_integrity/normalized_controls_fixture_pack.json` or its `service_version`
- Changes to the `get_integrity_assessment` signature, response shape or `ServiceError` vocabulary
- Changes to `src/shared/`, walkers, orchestrators, UI or the PRD
- Running the JSON schema inside the file loader
- Calling `validate_assessment` from any walker or orchestrator
- Raw control-feed ingestion or historical desk data

## Acceptance criteria

Every rejection is a `ValueError` (Pydantic `ValidationError` qualifies), never a `ServiceError`.

### Control input

1. **Explicit fields.** A serialized check that omits `reason_codes`, `evidence_refs` or `is_row_degraded` is rejected by the schema, pack model and file loader. Direct `NormalizedControlRecord` construction keeps its defaults: empty, empty and `false`.
2. **List types.** Null and bare-string `reason_codes` or `evidence_refs` are rejected by the schema, pack model, file loader and both typed constructors. In Python input, the pack model and both constructors accept only lists or tuples. Sets, frozensets, generators and dict views are rejected.
3. **Boolean flag.** Null, `0` and `"false"` for `is_row_degraded` are rejected, not coerced, by the schema, pack model, file loader and `NormalizedControlRecord`.
4. **PASS.** A `PASS` with `is_row_degraded = true` is rejected by the schema and `NormalizedControlRecord`. A `PASS` with any reason or evidence is rejected by the schema and both typed models.
5. **Non-pass reasons.** `WARN`, `FAIL` and `UNKNOWN` with no reason code are rejected even when evidence is present, by the schema and both typed models.
6. **Code matching.** Every code in a list must be permitted for the check type and state. `<CHECK_TYPE>_WARN` and `<CHECK_TYPE>_FAIL` match only that type and state. `CHECK_RESULT_MISSING` is allowed only on `UNKNOWN`. One valid code does not excuse another. The schema and both typed models agree.
7. **Evidence exceptions.** `CONTROL_ROW_DEGRADED` and `EVIDENCE_REF_MISSING` are allowed on any non-pass state and satisfy criterion 5 (recheck for `CONTROL_ROW_DEGRADED`). Empty evidence is allowed on `WARN` and `FAIL` only with `EVIDENCE_REF_MISSING`, and on `UNKNOWN` only with `EVIDENCE_REF_MISSING` or `CHECK_RESULT_MISSING`.
8. **Blank identifiers.** Empty or whitespace-only `service_version`, `data_version`, `calendar_basis`, snapshot `snapshot_id` and row `snapshot_id` are each rejected by the schema, pack model and file loader (recheck for surrounding whitespace).
9. **Normalization.** Duplicate or unsorted `reason_codes` in otherwise valid serialized or constructor input are accepted, then deduplicated and sorted.
10. **Index revalidation.** `ControlsIntegrityFixtureIndex(pack)` and `pack.build_index()` revalidate the complete typed pack without coercion. A pack that fails, or whose values would change, raises `ValueError` before an index is returned. This includes typed copies with invalid containers, coercible values, unsorted codes, a contradictory state or a blank identifier.
11. **Service propagation.** If the default pack is invalid when first loaded inside `get_integrity_assessment`, the `ValueError` propagates unchanged. No assessment or `ServiceError` is returned.

### Service results

12. **Degraded rows.** A degraded non-pass check keeps its state, source reasons and usable evidence, gains `CONTROL_ROW_DEGRADED` if the source omits it, and makes the assessment `DEGRADED`. A degraded failure reaches the pinned daily-run handoff with both reason codes. The code without the flag does not by itself change `assessment_status` (recheck).
13. **Late evidence.** References dated after `as_of_date` are omitted and earlier or undated ones are kept. If a non-pass check had references and none remain, it keeps its state, gains `EVIDENCE_REF_MISSING`, and the assessment is `DEGRADED`.

### `validate_assessment`

14. **Interface.** It is exported from `src.modules.controls_integrity` with the PRD signature and returns `None` when consistent. It accepts every assessment the service returns, with or without the source index.
15. **Always checked.** With or without an index, it rejects:
    - checks missing or out of canonical order
    - an evidence reference dated after `as_of_date`
    - `trust_state`, `false_signal_risk`, `blocking_reason_codes` or `cautionary_reason_codes` that differ from the values derived from the checks
    - `generated_at` other than 18:00 UTC on `as_of_date`
16. **Status without an index.** Any `UNKNOWN` check or `EVIDENCE_REF_MISSING` code requires `DEGRADED`. Otherwise, a `CONTROL_ROW_DEGRADED` code accepts `OK` or `DEGRADED` (recheck). Otherwise `OK` is required.
17. **With an index.** It also rejects an unknown `snapshot_id`, a snapshot for another date, a different `service_version` or `data_version`, a target with no control record, check results that differ from those derived from the pinned records, and an `assessment_status` that disagrees with those checks and the source flags.
18. **No side effects.** It never loads a default pack, calls `get_integrity_assessment`, emits a service event or changes its input. It does not duplicate the trust, risk, reason or status derivation rules.

### Replay

19. The fixture pack data and its `service_version` are unchanged, and every existing fixture assessment is identical before and after this change.

## Test intent

Test type: unit tests in the two listed test files. Existing replay and orchestrator tests must pass unmodified.

### Already covered by the reused commits

- Omitted fields and `0` or `"false"` flags through the schema, pack model and loader (1, 3)
- `PASS` contradictions, reasonless non-pass checks, evidence exceptions and sample code mismatches (4 to 7)
- Blank pack identifiers and blank snapshot `snapshot_id` through the schema and pack model (8)
- Typed copies with bad flags or empty reasons through `build_index()` (10)
- Degraded failure through the pinned handoff (12)
- `validate_assessment` in both modes for trust, risk, reasons and status; no service event or default-pack load; late evidence; changed evidence; version and snapshot mismatch (14 to 18, in part)

### Tests the coder must add

| # | Test | Criterion |
| --- | --- | --- |
| T1 | Changed `generated_at` rejected with and without an index | 15 |
| T2 | Index revalidation through both the constructor and `build_index()`: mismatched code, failure changed to `PASS` with its reasons kept, unsorted and duplicate codes, plain-string enum values, blank row and pack identifiers, and frozenset evidence. Each raises `ValueError`. | 10 |
| T3 | Blank row `snapshot_id` through the schema, pack model and loader; every other blank identifier through the loader | 8 |
| T4 | Explicit null for all three fields, and bare strings for both lists, through the schema, pack model, loader and typed constructors. The reused test's `None` case deletes the field, so it does not test null. | 2, 3 |
| T5 | Set, frozenset, generator and dict-view `evidence_refs` rejected by the pack model and both typed constructors; list and tuple accepted | 2 |
| T6 | Duplicate and unsorted reason codes accepted by the schema, then normalized by the pack model, loader and both constructors | 9 |
| T7 | Every check type, non-pass state and reason code: the schema and both typed models give the same expected result | 6, 7 |
| T8 | Contradictory rows (degraded `PASS`, reasonless failure, mismatched code) rejected through the loader | 4 to 6 |
| T9 | An invalid default pack raises `ValueError` from `get_integrity_assessment`; clear the cached default index before and after | 11 |
| T10 | Late evidence on `FAIL` and `UNKNOWN`, and a mix of late and usable references | 13 |
| T11 | `CONTROL_ROW_DEGRADED` without the flag leaves status `OK` (recheck) | 12 |
| T12 | `validate_assessment` accepts service output, in both modes, for a missing required check, a degraded row and filtered late evidence, using an index built from a modified pack | 14, 17 |
| T13 | Without an index: `OK` and `DEGRADED` both accepted for a `CONTROL_ROW_DEGRADED` check (recheck); `OK` rejected with `EVIDENCE_REF_MISSING` | 16 |
| T14 | With an index: a snapshot for another date and a target with no control records rejected | 17 |
| T15 | Missing and reordered checks rejected, using a typed copy to bypass the model | 15 |
| T16 | All existing fixture assessments match the pre-change baseline (see Evidence and replay) | 19 |

## Evidence and replay

- Rejection must never turn a missing or invalid check into a pass. Rejected input returns no partial index or assessment.
- Missing evidence stays visible as `EVIDENCE_REF_MISSING`. Source reasons and usable references are never dropped.
- Snapshot and version pins come from the supplied assessment and index. No wall-clock time or latest-snapshot fallback is used.
- No `service_version` bump or fixture refresh is expected. If one appears necessary, stop.
- Baseline for T16: build the default index. For each distinct snapshot, node and measure, in first-seen pack row order, call `get_integrity_assessment` with that index and `snapshot_id`. Join the `model_dump_json()` results with newlines and take the SHA-256 of the UTF-8 text. At `6bc2072`, before any code change, this gives 11 assessments and `9d1bd0b3e6d2120f15bdf83d36b2c0b20f6577b57a3e8c28a048bbdd86e95124`. The reused commits give the same value.

## Verification

Run from the repository root:

```bash
python -m pytest -q tests/unit/modules/controls_integrity tests/replay/controls_integrity
python -m pytest -q tests/unit/walkers/data_controller tests/unit/orchestrators tests/integration/orchestrators
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy src/ agent_runtime/
git diff --check
git diff --name-only <base>..HEAD
```

`<base>` is the merged or stacked spec commit. The last command must list only files in the target area.

## Stop conditions

Stop and return to PM or the PRD author if:

- the spec change has not passed review, or this item has not been rechecked against it
- any "recheck" criterion conflicts with the revised PRD
- a fixture assessment, fixture data or `service_version` would have to change
- a rule needs a new reason code, a new status or different trust precedence
- a file outside the target area must change, including an existing walker, orchestrator or replay test
- the reused commits no longer apply cleanly to the base

## Review focus

- Each rule holds at every boundary the PRD lists for it, with schema and model parity
- Every rejection is a `ValueError`, including index construction
- `validate_assessment` and `get_integrity_assessment` share one set of derivation rules
- The three rules missing from the earlier candidate item are tested: `generated_at`, index revalidation and blank identifiers
- The diff stays inside the target area

## Suggested agent

Coding Agent, after the conditions in Status are met. Independent Review Agent next. A human decides whether to merge.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - CONDITIONAL. The PRD exists and is linked. Its revision needs review and human merge.
2. **Scope clarity** - Met. One outcome: control input and assessment consistency checks.
3. **Dependency clarity** - CONDITIONAL. The work items are done. The spec revision is outstanding.
4. **Target location** - Met. Eight named files.
5. **Acceptance clarity** - CONDITIONAL. Criteria 7, 8, 12 and 16 need rechecking.
6. **Test clarity** - Met for `6bc2072`. T3, T11 and T13 need rechecking.
7. **Evidence / replay** - Met. A baseline digest and no version bump are specified.
8. **Decision closure** - CONDITIONAL. The controls owner must confirm the `CONTROL_ROW_DEGRADED` rule. No new ADR is needed.
9. **Shared infra** - Met. Canon is linked and there is no adoption impact.
