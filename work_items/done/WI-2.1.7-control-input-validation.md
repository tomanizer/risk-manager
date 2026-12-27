# WI-2.1.7

## Status

**DONE** - Merged to `main` on 2026-12-27: the specification in [PR #219](https://github.com/tomanizer/risk-manager/pull/219) and the implementation in [PR #220](https://github.com/tomanizer/risk-manager/pull/220). The repository owner instructed the merge. Before it, an independent agent review passed, CI passed and a Codex review had no findings. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Record before the merge

Kept as written at the time. The merges on 2026-12-27 cleared every condition below.

**IN PROGRESS. Spec reviewed, human stack approval given.** Coding started on a local stack before any human approval. On 2026-12-25 the repository owner explicitly approved building this item on its reviewed, unmerged specs. The spec must still merge before this code, or ahead of it in the same stack.

This item matches PRD-2.1 at spec commit `7c5de31`, which passed independent review and is not merged to `main`. The owner has approved carrying it in the same stack below the code change. If the PRD text changes, recheck this item first.

## Linked PRD

`docs/prds/phase-2/PRD-2.1-controls-production-integrity-assessment-service.md`

Governing sections: "Control input validation", `ControlCheckResult`, `EvidenceRef`, `validate_assessment`, business rules 4 to 11, the invalid-input, missing-check, degraded-row and late-evidence cases, outcome precedence, and the replay requirements.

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

Merged first: the PRD-2.1 change at `7c5de31` (PR #219).

## Scope

- Enforce the PRD control input rules in the fixture schema, pack model, file loader, typed constructors and index constructor.
- Export `validate_assessment(assessment, *, controls_fixture_index=None) -> None` from the `controls_integrity` package, using the same derivation helpers as `get_integrity_assessment`.
- Reuse the implementation in commits `30efc50`, `bbfdc83`, `446a2de`, `270738d` and `3caf13a`, in that order, without the work-item edit in `270738d`.
- Close the three code gaps and add the missing tests listed below.

### Code gaps in the reused commits

1. `evidence_refs` accepts sets, frozensets, deques, generators and dict views in `NormalizedControlRecord` and `ControlCheckResult`, and so in Python input to the pack model. The PRD allows only lists or tuples. `reason_codes` already rejects other containers.
2. A typed row copy whose `evidence_refs` is a set or frozenset raises `TypeError` when the index is built. The PRD requires `ValueError`. `pack.model_dump(warnings="error")` in the `ControlsIntegrityFixtureIndex` constructor fails before revalidation starts, so the fix for gap 1 in `contracts/models.py` does not cover this. Fix it in `src/modules/controls_integrity/fixtures/loader.py`.
3. Leading or trailing whitespace in `service_version`, `data_version`, a snapshot `snapshot_id` or a row `snapshot_id` is not rejected as the PRD requires. The schema accepts all four. The pack model and loader accept padded versions, strip a padded row `snapshot_id`, and accept a padded snapshot `snapshot_id` when the snapshot has no rows. The fix must:
   - use a schema pattern that rejects a trailing newline. In Python's regex engine, a pattern such as `^\S(.*\S)?$` accepts `"v1\n"`, because `$` also matches before a final newline.
   - check a serialized row `snapshot_id` before `NormalizedControlRecord` strips it
   - check the snapshot's own `snapshot_id` directly, not only by comparison with its rows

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

- Rejecting `CONTROL_ROW_DEGRADED` when `is_row_degraded` is `false`. Current documented behaviour stays. Any tightening needs a controls-owner decision and a separate spec change.
- Repairing, coercing or migrating externally saved packs or assessments
- Changing whitespace stripping in the typed `NormalizedControlRecord` or `IntegrityAssessment` constructors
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
7. **Evidence exceptions.** `CONTROL_ROW_DEGRADED` and `EVIDENCE_REF_MISSING` are allowed on any non-pass state and satisfy criterion 5. Empty evidence is allowed on `WARN` and `FAIL` only with `EVIDENCE_REF_MISSING`, and on `UNKNOWN` only with `EVIDENCE_REF_MISSING` or `CHECK_RESULT_MISSING`.
8. **Blank identifiers.** Empty or whitespace-only `service_version`, `data_version`, `calendar_basis`, snapshot `snapshot_id` and row `snapshot_id` are each rejected by the schema, pack model and file loader.
9. **Normalization.** Duplicate or unsorted `reason_codes` in otherwise valid serialized or constructor input are accepted, then deduplicated and sorted.
10. **Index revalidation.** `ControlsIntegrityFixtureIndex(pack)` and `pack.build_index()` revalidate the complete typed pack without coercion. A pack that fails, or whose values would change, raises `ValueError` before an index is returned. This includes typed copies with invalid containers (including set and frozenset `evidence_refs`), coercible values, unsorted codes, a contradictory state, or a blank or padded identifier.
11. **Service propagation.** If the default pack is invalid when first loaded inside `get_integrity_assessment`, the `ValueError` propagates unchanged. No assessment or `ServiceError` is returned.
12. **Exact identifiers.** Leading or trailing whitespace, including a newline, in `service_version`, `data_version`, a snapshot `snapshot_id` or a row `snapshot_id` is rejected, not stripped, by the schema and for serialized input to the pack model or file loader. `calendar_basis` must only be non-blank. Typed `NormalizedControlRecord` and `IntegrityAssessment` constructors still strip whitespace.
13. **Outcome precedence.** Invalid control input raises `ValueError` before `MISSING_SNAPSHOT`, `MISSING_NODE`, `MISSING_CONTROL_CONTEXT`, any returned assessment and the snapshot/date mismatch check. Request validation that does not need the control index, such as a blank `snapshot_id` argument, still comes first.
14. **Externally saved data.** A saved pack that breaks these rules raises `ValueError` on load under the unchanged `service_version`. A saved assessment that breaks them raises `ValueError` when loaded through `IntegrityAssessment` or passed to `validate_assessment`. Neither is repaired or coerced. The one exception is existing typed-constructor behaviour: `IntegrityAssessment` still strips identifier whitespace (criterion 12) and sorts reason codes.

### Service results

15. **Degraded rows.** A degraded non-pass check keeps its state, source reasons and usable evidence, gains `CONTROL_ROW_DEGRADED` if the source omits it, and makes the assessment `DEGRADED`. A degraded failure reaches the pinned daily-run handoff with both reason codes. The code without the flag does not by itself change `assessment_status`.
16. **Late evidence.** References dated after `as_of_date` are omitted and earlier or undated ones are kept. If a non-pass check had references and none remain, it keeps its state, gains `EVIDENCE_REF_MISSING`, and the assessment is `DEGRADED`.

### `validate_assessment`

17. **Interface.** It is exported from `src.modules.controls_integrity` with the PRD signature and returns `None` when consistent. It accepts every assessment the service returns, with or without the source index.
18. **Always checked.** With or without an index, it rejects:
    - checks missing or out of canonical order
    - an evidence reference dated after `as_of_date`
    - `trust_state`, `false_signal_risk`, `blocking_reason_codes` or `cautionary_reason_codes` that differ from the values derived from the checks
    - `generated_at` other than 18:00 UTC on `as_of_date`
19. **Status without an index.** Any `UNKNOWN` check or `EVIDENCE_REF_MISSING` code requires `DEGRADED`. Otherwise, a `CONTROL_ROW_DEGRADED` code accepts `OK` or `DEGRADED`. Otherwise `OK` is required.
20. **With an index.** It also rejects an unknown `snapshot_id`, a snapshot for another date, a different `service_version` or `data_version`, a target with no control record, check results that differ from those derived from the pinned records, and an `assessment_status` that disagrees with those checks and the source flags.
21. **No side effects.** It never loads a default pack, calls `get_integrity_assessment`, emits a service event or changes its input. It does not duplicate the trust, risk, reason or status derivation rules.

### Replay

22. The fixture pack data and its `service_version` are unchanged, and every existing fixture assessment is identical before and after this change.

## Test intent

Test type: unit tests in the two listed test files. Every test already on `main` must pass unmodified. The coder only adds tests and imports.

### Already covered by the reused commits

- Omitted fields and `0` or `"false"` flags through the schema, pack model and loader (1, 3)
- `PASS` contradictions, reasonless non-pass checks, evidence exceptions and sample code mismatches (4 to 7)
- Blank pack identifiers and blank snapshot `snapshot_id` through the schema and pack model (8)
- Typed copies with bad flags or empty reasons through `build_index()` (10)
- Degraded failure through the pinned handoff (15)
- `validate_assessment` in both modes for trust, risk, reasons and status; no service event or default-pack load; late evidence; changed evidence; version and snapshot mismatch (17 to 21, in part)

### Tests the coder must add

| # | Test | Criterion |
| --- | --- | --- |
| T1 | Changed `generated_at` rejected with and without an index | 18 |
| T2 | Index revalidation through both the constructor and `build_index()`: mismatched code, failure changed to `PASS` with its reasons kept, unsorted and duplicate codes, plain-string enum values, blank and padded row and pack identifiers, set evidence and frozenset evidence. Each raises `ValueError`. | 10 |
| T3 | Blank row `snapshot_id` through the schema, pack model and loader; every other blank identifier through the loader | 8 |
| T4 | Explicit null for all three fields, and bare strings for both lists, through the schema, pack model, loader and each typed constructor that has the field. Also `0` and `"false"` flags through `NormalizedControlRecord`. The reused test's `None` case deletes the field, so it does not test null. | 2, 3 |
| T5 | Set, frozenset, generator and dict-view `evidence_refs` rejected by the pack model and both typed constructors; list and tuple accepted | 2 |
| T6 | Duplicate and unsorted reason codes accepted by the schema, then normalized by the pack model, loader and both constructors | 9 |
| T7 | Every check type, non-pass state and reason code: the schema and both typed models give the same expected result | 6, 7 |
| T8 | Contradictory rows (degraded `PASS`, reasonless failure, mismatched code) rejected through the loader | 4 to 6 |
| T9 | An invalid default pack raises `ValueError` from `get_integrity_assessment`; clear the cached default index before and after | 11 |
| T10 | Late evidence on `FAIL` and `UNKNOWN`, and a mix of late and usable references | 16 |
| T11 | Pin the deliberate current behaviour: a `WARN` row and a `FAIL` row, each with evidence, `CONTROL_ROW_DEGRADED`, its check-specific code and `is_row_degraded = false`, each give `assessment_status = OK` when no other check degrades it. The check result keeps `CONTROL_ROW_DEGRADED`. | 15 |
| T12 | `validate_assessment` accepts service output, in both modes, for a missing required check, a degraded row and filtered late evidence, using an index built from a modified pack | 17, 20 |
| T13 | Without an index: `OK` and `DEGRADED` both accepted for a `CONTROL_ROW_DEGRADED` check; `OK` rejected with `EVIDENCE_REF_MISSING` | 19 |
| T14 | With an index: a snapshot for another date and a target with no control records rejected | 20 |
| T15 | Missing and reordered checks rejected, using a typed copy to bypass the model | 18 |
| T16 | All existing fixture assessments match the pre-change baseline (see Evidence and replay) | 22 |
| T17 | Leading space, trailing space and trailing newline in each of the four exact identifiers rejected by the schema, pack model and loader. The trailing newline must be tested directly against the schema. Include a padded snapshot `snapshot_id` with no rows, and a padded row `snapshot_id` under an unpadded snapshot. | 12 |
| T18 | Padded `calendar_basis` accepted; typed `NormalizedControlRecord` and `IntegrityAssessment` constructors still strip padded identifiers | 12 |
| T19 | With an invalid default pack, `ValueError` is raised for requests that would otherwise give a missing snapshot, a missing node, missing control context, a snapshot/date mismatch and a normal assessment. A blank `snapshot_id` argument still gives its own request error. | 13 |
| T20 | A saved assessment with a mismatched reason code raises when loaded; one with a contradictory `trust_state` loads, then raises in `validate_assessment`. A saved pack with the current `service_version` and an invalid row raises through the loader. | 14 |

## Evidence and replay

- Rejection must never turn a missing or invalid check into a pass. Rejected input returns no partial index or assessment.
- Missing evidence stays visible as `EVIDENCE_REF_MISSING`. Source reasons and usable references are never dropped.
- Snapshot and version pins come from the supplied assessment and index. No wall-clock time or latest-snapshot fallback is used.
- No `service_version` bump or fixture refresh is expected. If one appears necessary, stop.
- Baseline for T16: build the default index. For each distinct snapshot, node and measure, in first-seen pack row order, call `get_integrity_assessment` with that index and `snapshot_id`. Join the `model_dump_json()` results with newlines and take the SHA-256 of the UTF-8 text. At `7c5de31`, before any code change, this gives 11 assessments and `9d1bd0b3e6d2120f15bdf83d36b2c0b20f6577b57a3e8c28a048bbdd86e95124`. The reused commits give the same value.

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

- the reviewed spec change has not been merged or approved for the stack
- the PRD text this item relies on changes
- an existing test on `main` would have to change
- a fixture assessment, fixture data or `service_version` would have to change
- a rule needs a new reason code, a new status or different trust precedence
- a file outside the target area must change, including an existing walker, orchestrator or replay test
- the reused commits no longer apply cleanly to the base

## Review focus

- Each rule holds at every boundary the PRD lists for it, with schema and model parity
- Every rejection is a `ValueError`, including index construction
- `validate_assessment` and `get_integrity_assessment` share one set of derivation rules
- The three rules missing from the earlier candidate item are tested: `generated_at`, index revalidation and blank identifiers
- Identifier whitespace is rejected at serialized boundaries without changing typed-constructor stripping
- The diff stays inside the target area

## Suggested agent

Coding Agent, after the condition in Status is met. Independent Review Agent next. A human decides whether to merge.

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - Met. The PRD change at `7c5de31` merged in PR #219, before this code.
2. **Scope clarity** - Met. One outcome: control input and assessment consistency checks.
3. **Dependency clarity** - Met. Work items are done and the spec is merged.
4. **Target location** - Met. Eight named files.
5. **Acceptance clarity** - Met. Twenty-two pass/fail criteria.
6. **Test clarity** - Met. Existing coverage and twenty tests to add are listed.
7. **Evidence / replay** - Met. A baseline digest and no version bump are specified.
8. **Decision closure** - Met. `CONTROL_ROW_DEGRADED` tightening is out of scope. No new ADR is needed.
9. **Shared infra** - Met. Canon is linked and there is no adoption impact.
