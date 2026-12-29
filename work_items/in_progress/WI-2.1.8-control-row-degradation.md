# WI-2.1.8

## Status

**IN PROGRESS** - Reject contradictory control-row degradation claims. The PM recorded the repository owner's 2026-12-29 reply in PRD-2.1. No blockers remain.

## Linked PRD

`docs/prds/phase-2/PRD-2.1-controls-production-integrity-assessment-service.md`

The governing sections are "Control input validation", `validate_assessment`, business rules 6 to 11, the invalid-input and degraded-row cases, and "Replay requirements". This item supersedes the exceptions that WI-2.1.7 allowed for a false source flag and for saved assessments (criteria 15 and 19, tests T11 and T13).

## Linked ADRs

- ADR-001
- ADR-002
- ADR-003
- ADR-004

## Linked shared infra

- `docs/shared_infra/index.md`
- `docs/shared_infra/telemetry.md`
- `docs/shared_infra/adoption_matrix.md`

Keep shared evidence, errors and telemetry unchanged. No migration or adoption change is required.

## Purpose

Prevent an assessment from reporting `OK` while its checks say a source row was degraded. A valid source can supply `CONTROL_ROW_DEGRADED` only on a flagged row, and the service adds it when a flagged row omits it. A saved check therefore carries enough information to determine status without a source lookup.

## Scope

Enforce the one-way input rule in the fixture schema and typed controls module. Reject the contradiction when loading or indexing a pack, including unchecked typed copies at index construction. Remove the ambiguous-status exception in `validate_assessment`. Keep a single status derivation shared with `get_integrity_assessment`.

| `is_row_degraded` | `CONTROL_ROW_DEGRADED` present | Result for an otherwise valid non-pass row |
| --- | --- | --- |
| false | no | Existing rules apply |
| false | yes | Reject before assessment |
| true | no | Keep the source row unchanged, add the code to the returned check and require `DEGRADED` |
| true | yes | Keep the code once on the returned check and require `DEGRADED` |

A non-pass row always needs at least one permitted reason and must meet the existing evidence requirements. A `PASS` still requires a false flag, no reasons and no evidence.

## Out of scope

- Any change to trust precedence, evidence filtering, reason vocabulary, request validation, service errors or returned fields
- A flag on `ControlCheckResult`, a rule for undeclared attributes on in-memory assessments or a new validation API
- Changes to default fixture data, versions, shared infrastructure, risk analytics, walkers, orchestrators, run IDs or events

## Dependencies

- WI-2.1.7-control-input-validation (done, PR #220)

## Target area

- `fixtures/controls_integrity/normalized_controls_fixture_pack.schema.json`
- `src/modules/controls_integrity/contracts/models.py` for `NormalizedControlRecord`
- `src/modules/controls_integrity/fixtures/loader.py` only where needed for pack, loader or index enforcement. Reuse typed validation.
- `src/modules/controls_integrity/service.py` for status derivation and validation
- `tests/unit/modules/controls_integrity/test_contracts.py`
- `tests/unit/modules/controls_integrity/test_control_input_validation.py`
- `tests/unit/modules/controls_integrity/test_integrity_service.py`

## Acceptance criteria

1. The fixture schema rejects a contradictory row. `NormalizedControlRecord`, `ControlsIntegrityFixturePack`, `load_controls_integrity_fixture_pack`, `ControlsIntegrityFixtureIndex(pack)` and `pack.build_index()` each raise `ValueError` for the contradiction. A Pydantic `ValidationError` qualifies. No index, assessment or `ServiceError` is returned. Invalid default input still propagates through the service.
2. The rule applies to `WARN`, `FAIL` and `UNKNOWN` with the code alone, repeated or mixed with other reasons. The typed row's omitted flag still defaults to false and therefore also rejects the code. Serialized fields remain mandatory.
3. Both cases with a true flag preserve the check state, other source reasons and usable evidence. The service returns sorted, deduplicated codes and the same blocking or cautionary union and trust state as before. The standalone `ControlCheckResult` has no source flag and still accepts the code on otherwise valid non-pass checks.
4. Without an index, `validate_assessment` requires `DEGRADED` for any `UNKNOWN` check or any check with `CONTROL_ROW_DEGRADED` or `EVIDENCE_REF_MISSING`. Otherwise it requires `OK`. A contradiction raises `ValueError`. With an index, the pinned source, version, check and status comparisons still apply.
5. Every assessment from valid inputs passes both modes. Validation returns `None`, makes no default lookup, emits no service event and leaves its input unchanged. The replay baseline below still passes.

## Test intent

### Existing tests to change

All paths below are relative to `tests/unit/modules/controls_integrity/`. Keep each test focused on its original assertion unless this item replaces that assertion.

| File | Test | Required change |
| --- | --- | --- |
| test_contracts.py | `NormalizedControlRecordCheckSemanticsTest.test_reason_codes_deduplicated_and_sorted` | Use a true flag so this stays a valid row. |
| test_contracts.py | `NormalizedControlRecordCheckSemanticsTest.test_unknown_empty_evidence_requires_explanatory_reason` | Use a true flag so missing evidence is the only defect. |
| test_control_input_validation.py | `test_missing_evidence_exceptions_are_explicit` | Supply a true flag for the degraded code so evidence remains the issue. |
| test_control_input_validation.py | `test_non_dict_mapping_gets_the_same_reason_code_rules` | Flag the valid typed input row. Keep the result mapping free of a flag. |
| test_control_input_validation.py | `test_duplicate_and_unsorted_reasons_are_normalized` | Flag the valid row and retain the normalization assertions at every boundary. |
| test_control_input_validation.py | `test_schema_and_models_agree_on_every_reason_code` | Exercise both flag values. Schema and row agree. Compute the expected result separately for `ControlCheckResult`, which has no flag. |
| test_control_input_validation.py | `test_index_rejects_invalid_typed_row_copies` | Set a true flag for unsorted codes to isolate ordering. Add an otherwise valid, sorted contradictory copy. |
| test_integrity_service.py | `test_reason_codes_sorted_and_deduplicated` | Set true flags on both patched warning rows with the shared code. Keep their source codes in canonical order. |
| test_integrity_service.py | `test_degraded_code_without_flag_does_not_degrade_assessment` | Replace the old acceptance test with input rejection and the saved-status checks below. |
| test_integrity_service.py | `test_missing_evidence_reason_requires_degraded_status` | Flag rows that carry the code, remove the ambiguity assumption and retain separate coverage for missing evidence and unknown checks without the code. |

### Additional coverage

- Use otherwise valid rows with usable evidence. Check each non-pass state with the code alone and in mixed lists, including a duplicate, through the schema, typed record, pack model and file loader. Include the typed default flag. Prove that changing only the flag to true restores validity.
- Exercise a contradictory typed row nested in a snapshot passed to the pack model, and a pack built with unchecked `model_copy` updates at both index entry points. Keep identifiers, enum types, ordering and evidence valid to isolate the new rule.
- Load a contradictory default pack through the service and check propagation of `ValueError`. Restore the default-index cache after the test.
- For `WARN` and `FAIL`, use a flagged row with complete evidence and no other degradation. Round-trip the service assessment through `IntegrityAssessment.model_validate_json`. The genuine `DEGRADED` result passes both modes. Changing only its status to `OK` must fail both. Also show that a clean unflagged row still requires `OK` when no other check degrades the assessment.
- Keep `test_validate_accepts_degraded_row_that_omits_its_reason` and `test_degraded_failure_keeps_source_evidence_and_both_reasons` as regression coverage for the reverse case and the pinned v1 handoff.

## Evidence and replay

Valid inputs give identical results under the existing `service_version`. Keep `test_existing_fixture_assessments_match_the_recorded_baseline` unchanged, including its digest of 11 assessments. Older contradictory packs and saved assessments now fail validation under the same version. Correct the source instead of rewriting saved evidence.

## Verification

Run the controls unit and replay suites, Data Controller Walker tests, orchestrator unit and integration tests, and the full push gate.

```bash
python -m pytest -q tests/unit/modules/controls_integrity tests/replay/controls_integrity
python -m pytest -q tests/unit/walkers/data_controller tests/unit/orchestrators tests/integration/orchestrators
python scripts/ci/run_push_gate.py --python --skills
```

## Stop conditions

Return to PM if the rule requires a new status, a change to any valid result, a version bump, a fixture refresh or edits outside the target area.

## Review focus

Check rejection at every boundary, especially typed copies and the false default. Verify the reverse case, unchanged evidence and standalone check rules, and rejection of an `OK` claim even when the degraded code is the only sign of degradation.

## Suggested agent

Coding Agent, followed by an independent Review Agent.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. PRD-2.1 states the rule and its consequence for saved assessments.
2. **Scope clarity** - Met. One contradiction in the controls module.
3. **Dependency clarity** - Met. WI-2.1.7 is done.
4. **Target location** - Met. Seven files listed.
5. **Acceptance clarity** - Met. Input and saved-status outcomes are explicit.
6. **Test clarity** - Met. Existing tests and additional cases are listed.
7. **Evidence / replay** - Met. Existing fixture baseline and replay implications are explicit.
8. **Decision closure** - Met. No architecture or methodology decision remains for this item.
9. **Shared infra** - Met. No adoption or migration impact.
