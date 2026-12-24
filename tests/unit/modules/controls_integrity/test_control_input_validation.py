"""Exercise the same check semantics at the schema, input and handoff boundaries."""

from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from src.modules.controls_integrity.contracts import ControlCheckResult, ReasonCode
from src.modules.controls_integrity.fixtures import (
    ControlsIntegrityFixturePack,
    load_controls_integrity_fixture_pack,
    resolve_default_controls_integrity_fixture_path,
)
from src.orchestrators.daily_risk_investigation import HandoffStatus, start_daily_run


@pytest.fixture
def controls():
    path = resolve_default_controls_integrity_fixture_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    schema = json.loads(path.with_suffix(".schema.json").read_text(encoding="utf-8"))
    snapshot = next(s for s in data["snapshots"] if s["as_of_date"] == "2026-01-06")
    data["snapshots"] = [snapshot]
    row = next(r for r in snapshot["rows"] if r["check_state"] == "FAIL")
    return data, row, Draft202012Validator(schema)


@pytest.mark.parametrize(
    "field, value",
    [("reason_codes", None), ("evidence_refs", None), ("is_row_degraded", None), ("is_row_degraded", 0), ("is_row_degraded", "false")],
)
def test_pass_requires_explicit_normalized_inputs(controls, tmp_path, field, value):
    data, row, validator = controls
    row.update(check_state="PASS", reason_codes=[], evidence_refs=[], is_row_degraded=False)
    validator.validate(data)
    if value is None:
        del row[field]
    else:
        row[field] = value
    path = tmp_path / "controls.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match=field):
        ControlsIntegrityFixturePack.model_validate(data)
    with pytest.raises(ValidationError, match=field):
        load_controls_integrity_fixture_pack(path)


@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
def test_evidence_alone_cannot_explain_a_nonpass(controls, state):
    data, row, validator = controls
    assert row["evidence_refs"]
    row.update(check_state=state, reason_codes=[])
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match="reason_codes"):
        ControlsIntegrityFixturePack.model_validate(data)
    with pytest.raises(ValidationError, match="reason_codes"):
        ControlCheckResult.model_validate({k: row[k] for k in ("check_type", "check_state", "reason_codes", "evidence_refs")})


@pytest.mark.parametrize("contradiction", ["degraded", "reasons", "evidence"])
def test_pass_cannot_be_degraded_or_carry_reasons_or_evidence(controls, contradiction):
    data, row, validator = controls
    row["check_state"] = "PASS"
    row["is_row_degraded"] = contradiction == "degraded"
    if contradiction != "reasons":
        row["reason_codes"] = []
    if contradiction != "evidence":
        row["evidence_refs"] = []
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match="PASS"):
        ControlsIntegrityFixturePack.model_validate(data)


@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
@pytest.mark.parametrize("reason", ["EVIDENCE_REF_MISSING", "CHECK_RESULT_MISSING", "CONTROL_ROW_DEGRADED"])
def test_missing_evidence_exceptions_are_explicit(controls, state, reason):
    data, row, validator = controls
    row.update(check_state=state, reason_codes=[reason], evidence_refs=[])
    allowed = reason == "EVIDENCE_REF_MISSING" or (state == "UNKNOWN" and reason == "CHECK_RESULT_MISSING")
    assert validator.is_valid(data) == allowed
    if allowed:
        ControlsIntegrityFixturePack.model_validate(data)
    else:
        with pytest.raises(ValidationError, match="reason_codes" if reason == "CHECK_RESULT_MISSING" else "evidence_refs"):
            ControlsIntegrityFixturePack.model_validate(data)


@pytest.mark.parametrize(
    ("state", "codes"),
    [
        ("WARN", ["RECONCILIATION_FAIL"]),
        ("FAIL", ["RECONCILIATION_WARN"]),
        ("FAIL", ["LINEAGE_FAIL"]),
        ("FAIL", ["RECONCILIATION_FAIL", "FRESHNESS_WARN"]),
        ("WARN", ["CHECK_RESULT_MISSING"]),
        ("UNKNOWN", ["RECONCILIATION_FAIL"]),
    ],
)
def test_check_and_severity_must_match_every_reason(controls, state, codes):
    data, row, validator = controls
    row.update(check_state=state, reason_codes=codes)
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match="inconsistent"):
        ControlsIntegrityFixturePack.model_validate(data)
    with pytest.raises(ValidationError, match="inconsistent"):
        ControlCheckResult.model_validate({k: row[k] for k in ("check_type", "check_state", "reason_codes", "evidence_refs")})


def test_degraded_failure_keeps_source_evidence_and_both_reasons(controls):
    data, row, validator = controls
    row["is_row_degraded"] = True
    validator.validate(data)
    index = ControlsIntegrityFixturePack.model_validate(data).build_index()
    record = next(r for r in index.pack.snapshots[0].rows if r.is_row_degraded)
    run = start_daily_run(record.as_of_date, record.snapshot_id, (record.node_ref,), record.measure_type, controls_fixture_index=index)
    assert run.degraded
    assert run.handoff[0].handoff_status == HandoffStatus.HOLD_BLOCKING_TRUST
    assert run.handoff[0].blocking_reason_codes == (ReasonCode.CONTROL_ROW_DEGRADED, ReasonCode.RECONCILIATION_FAIL)
    check = next(c for c in run.target_results[0].assessment.check_results if c.check_type == record.check_type)
    assert check.evidence_refs == record.evidence_refs
    assert check.reason_codes == run.handoff[0].blocking_reason_codes


@pytest.mark.parametrize("change", [{"is_row_degraded": None}, {"is_row_degraded": 0}, {"is_row_degraded": "false"}, {"reason_codes": ()}])
def test_index_rechecks_unsafe_typed_control_records(controls, change):
    data, _, _ = controls
    pack = ControlsIntegrityFixturePack.model_validate(data)
    snapshot = pack.snapshots[0]
    rows = tuple(row.model_copy(update=change) if row.check_state == "FAIL" else row for row in snapshot.rows)
    unsafe = pack.model_copy(update={"snapshots": (snapshot.model_copy(update={"rows": rows}),)})
    with pytest.raises(ValueError):
        unsafe.build_index()


@pytest.mark.parametrize("field", ["data_version", "service_version", "calendar_basis", "snapshot_id"])
def test_control_pack_pins_cannot_be_blank(controls, field):
    data, _, validator = controls
    if field == "snapshot_id":
        data["snapshots"][0].update(snapshot_id="   ", rows=[])
    else:
        data[field] = "   "
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match=field):
        ControlsIntegrityFixturePack.model_validate(data)
