"""Exercise the same check semantics at the schema, input and handoff boundaries."""

from __future__ import annotations

import json
from collections import deque
from types import MappingProxyType

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from src.modules.controls_integrity.contracts import (
    CheckState,
    CheckType,
    ControlCheckResult,
    EvidenceRef,
    NormalizedControlRecord,
    ReasonCode,
)
from src.modules.controls_integrity.fixtures import (
    ControlsIntegrityFixtureIndex,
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
    row.update(check_state=state, reason_codes=[reason], evidence_refs=[], is_row_degraded=reason == "CONTROL_ROW_DEGRADED")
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


CHECK_RESULT_FIELDS = ("check_type", "check_state", "reason_codes", "evidence_refs")
EXACT_IDENTIFIERS = ("service_version", "data_version", "snapshot_id", "row_snapshot_id")


def _load(data, tmp_path):
    path = tmp_path / "controls.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return load_controls_integrity_fixture_pack(path)


def _check_result_input(row):
    return {field: row[field] for field in CHECK_RESULT_FIELDS}


def _assert_serialized_pack_rejected(data, validator, tmp_path, match):
    assert not validator.is_valid(data)
    with pytest.raises(ValidationError, match=match):
        ControlsIntegrityFixturePack.model_validate(data)
    with pytest.raises(ValidationError, match=match):
        _load(data, tmp_path)


def _set_identifier(data, row, field, value):
    if field == "row_snapshot_id":
        row["snapshot_id"] = value
    elif field == "snapshot_id":
        # No rows, so only the snapshot's own check can reject the value.
        data["snapshots"][0].update(snapshot_id=value, rows=[])
    else:
        data[field] = value


def _replace_failed_row(pack, change):
    """Return a typed copy that bypasses validation on the one FAIL row."""
    snapshot = pack.snapshots[0]
    rows = tuple(row.model_copy(update=change) if row.check_state == CheckState.FAIL else row for row in snapshot.rows)
    return pack.model_copy(update={"snapshots": (snapshot.model_copy(update={"rows": rows}),)})


def _assert_index_rejects(pack):
    with pytest.raises(ValueError):
        ControlsIntegrityFixtureIndex(pack)
    with pytest.raises(ValueError):
        pack.build_index()


def test_typed_record_keeps_defaults_for_omitted_fields(controls):
    _, row, _ = controls
    row["check_state"] = "PASS"
    for field in ("reason_codes", "evidence_refs", "is_row_degraded"):
        del row[field]
    record = NormalizedControlRecord(**row)
    assert (record.reason_codes, record.evidence_refs, record.is_row_degraded) == ((), (), False)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("reason_codes", None),
        ("evidence_refs", None),
        ("is_row_degraded", None),
        ("reason_codes", "RECONCILIATION_FAIL"),
        ("evidence_refs", "EVIDENCE-1"),
    ],
)
def test_null_and_bare_string_values_are_rejected(controls, tmp_path, field, value):
    data, row, validator = controls
    validator.validate(data)
    row[field] = value
    _assert_serialized_pack_rejected(data, validator, tmp_path, field)
    with pytest.raises(ValidationError, match=field):
        NormalizedControlRecord(**row)
    if field in CHECK_RESULT_FIELDS:
        with pytest.raises(ValidationError, match=field):
            ControlCheckResult(**_check_result_input(row))


@pytest.mark.parametrize("value", [0, "false"])
def test_typed_record_does_not_coerce_degraded_flag(controls, value):
    _, row, _ = controls
    row["is_row_degraded"] = value
    with pytest.raises(ValidationError, match="is_row_degraded"):
        NormalizedControlRecord(**row)


@pytest.mark.parametrize("field", ["reason_codes", "evidence_refs"])
@pytest.mark.parametrize(
    "container",
    [
        set,
        frozenset,
        deque,
        lambda items: (item for item in items),
        lambda items: dict.fromkeys(items).keys(),
        lambda items: dict(enumerate(items)).values(),
    ],
    ids=["set", "frozenset", "deque", "generator", "dict_keys", "dict_values"],
)
def test_python_input_rejects_other_containers(controls, field, container):
    data, row, _ = controls
    items = [EvidenceRef(**ref) for ref in row["evidence_refs"]] if field == "evidence_refs" else row["reason_codes"]
    # Build a fresh container each time so a consumed generator cannot mask a gap.
    row[field] = container(items)
    with pytest.raises(ValidationError, match=field):
        ControlsIntegrityFixturePack.model_validate(data)
    row[field] = container(items)
    with pytest.raises(ValidationError, match=field):
        NormalizedControlRecord(**row)
    row[field] = container(items)
    with pytest.raises(ValidationError, match=field):
        ControlCheckResult(**_check_result_input(row))


@pytest.mark.parametrize("container", [list, tuple])
def test_python_input_accepts_lists_and_tuples(controls, container):
    data, row, _ = controls
    refs = tuple(EvidenceRef(**ref) for ref in row["evidence_refs"])
    row.update(evidence_refs=container(refs), reason_codes=container(row["reason_codes"]))
    pack = ControlsIntegrityFixturePack.model_validate(data)
    packed = next(r for r in pack.snapshots[0].rows if r.check_state == CheckState.FAIL)
    for check in (packed, NormalizedControlRecord(**row), ControlCheckResult(**_check_result_input(row))):
        assert check.evidence_refs == refs
        assert check.reason_codes == (ReasonCode.RECONCILIATION_FAIL,)


@pytest.mark.parametrize("model", [NormalizedControlRecord, ControlCheckResult])
def test_non_dict_mapping_gets_the_same_reason_code_rules(controls, model):
    _, row, _ = controls
    row["is_row_degraded"] = True
    values = row if model is NormalizedControlRecord else _check_result_input(row)
    values["reason_codes"] = {"RECONCILIATION_FAIL"}
    with pytest.raises(ValidationError, match="reason_codes"):
        model.model_validate(MappingProxyType(values))
    values["reason_codes"] = ["RECONCILIATION_FAIL", "CONTROL_ROW_DEGRADED"]
    check = model.model_validate(MappingProxyType(values))
    assert check.reason_codes == (ReasonCode.CONTROL_ROW_DEGRADED, ReasonCode.RECONCILIATION_FAIL)


def test_duplicate_and_unsorted_reasons_are_normalized(controls, tmp_path):
    data, row, validator = controls
    row["is_row_degraded"] = True
    row["reason_codes"] = ["RECONCILIATION_FAIL", "CONTROL_ROW_DEGRADED", "RECONCILIATION_FAIL"]
    validator.validate(data)
    checks = [NormalizedControlRecord(**row), ControlCheckResult(**_check_result_input(row))]
    for pack in (ControlsIntegrityFixturePack.model_validate(data), _load(data, tmp_path)):
        checks.append(next(r for r in pack.snapshots[0].rows if r.check_state == CheckState.FAIL))
    for check in checks:
        assert check.reason_codes == (ReasonCode.CONTROL_ROW_DEGRADED, ReasonCode.RECONCILIATION_FAIL)


@pytest.mark.parametrize("flag", [False, True])
@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
@pytest.mark.parametrize("check_type", [kind.value for kind in CheckType])
def test_schema_and_models_agree_on_every_reason_code(controls, check_type, state, flag):
    data, row, validator = controls
    data["snapshots"][0]["rows"] = [row]
    row["is_row_degraded"] = flag
    evidence = row["evidence_refs"]
    own = "CHECK_RESULT_MISSING" if state == "UNKNOWN" else f"{check_type}_{state}"
    permitted = {own, "CONTROL_ROW_DEGRADED", "EVIDENCE_REF_MISSING"}
    evidence_optional = {"EVIDENCE_REF_MISSING"} | ({"CHECK_RESULT_MISSING"} if state == "UNKNOWN" else set())
    for code in (reason.value for reason in ReasonCode):
        # The mixed list proves that one valid code does not excuse another.
        for codes in ([code], [own, code]):
            for refs in (evidence, []):
                row.update(check_type=check_type, check_state=state, reason_codes=codes, evidence_refs=refs)
                valid_result = set(codes) <= permitted and bool(refs or evidence_optional & set(codes))
                valid_row = valid_result and (flag or "CONTROL_ROW_DEGRADED" not in codes)
                actual = [validator.is_valid(data)]
                for model, values in ((NormalizedControlRecord, row), (ControlCheckResult, _check_result_input(row))):
                    try:
                        model.model_validate(values)
                    except ValidationError:
                        actual.append(False)
                    else:
                        actual.append(True)
                assert actual == [valid_row, valid_row, valid_result], (check_type, state, codes, refs, flag)


@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
@pytest.mark.parametrize("mixed", [False, True], ids=["alone", "mixed"])
@pytest.mark.parametrize("count", [1, 2], ids=["single", "repeated"])
def test_degraded_reason_requires_a_true_source_flag(controls, tmp_path, state, mixed, count):
    data, row, validator = controls
    codes = ["CONTROL_ROW_DEGRADED"] * count
    if mixed:
        codes.insert(0, "CHECK_RESULT_MISSING" if state == "UNKNOWN" else f"RECONCILIATION_{state}")
    row.update(check_state=state, reason_codes=codes, is_row_degraded=False)
    assert row["evidence_refs"]
    _assert_serialized_pack_rejected(data, validator, tmp_path, "is_row_degraded")
    with pytest.raises(ValidationError, match="is_row_degraded"):
        NormalizedControlRecord(**row)
    del row["is_row_degraded"]
    with pytest.raises(ValidationError, match="is_row_degraded"):
        NormalizedControlRecord(**row)

    row["is_row_degraded"] = True
    validator.validate(data)
    record = NormalizedControlRecord(**row)
    assert ControlCheckResult(**_check_result_input(row)).reason_codes == record.reason_codes
    for pack in (ControlsIntegrityFixturePack.model_validate(data), _load(data, tmp_path)):
        assert record in pack.build_index().pack.snapshots[0].rows


@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
@pytest.mark.parametrize("mixed", [False, True], ids=["alone", "mixed"])
def test_pack_and_index_reject_degraded_reason_in_unflagged_typed_copy(controls, state, mixed):
    data, row, _ = controls
    codes = ["CONTROL_ROW_DEGRADED"]
    if mixed:
        codes.append("CHECK_RESULT_MISSING" if state == "UNKNOWN" else f"RECONCILIATION_{state}")
    row.update(check_state=state, reason_codes=sorted(codes), is_row_degraded=True)
    data["snapshots"][0]["rows"] = [row]
    pack = ControlsIntegrityFixturePack.model_validate(data)
    snapshot = pack.snapshots[0]
    pack.build_index()
    unflagged = snapshot.rows[0].model_copy(update={"is_row_degraded": False})
    copied = snapshot.model_copy(update={"rows": (unflagged,)})
    with pytest.raises(ValidationError, match="is_row_degraded"):
        ControlsIntegrityFixturePack.model_validate({**data, "snapshots": [{**data["snapshots"][0], "rows": [unflagged]}]})
    with pytest.raises(ValidationError, match="is_row_degraded"):
        ControlsIntegrityFixturePack.model_validate({**data, "snapshots": (copied,)})
    unsafe = pack.model_copy(update={"snapshots": (copied,)})
    with pytest.raises(ValidationError, match="is_row_degraded"):
        ControlsIntegrityFixturePack.model_validate(unsafe)
    _assert_index_rejects(unsafe)


def _assert_revalidation_and_index_reject(value):
    # A rejected first lookup must not exhaust a source and turn a retry into an empty index.
    for _ in range(2):
        with pytest.raises(ValueError):
            ControlsIntegrityFixturePack.model_validate(value).build_index()
        with pytest.raises(ValueError):
            ControlsIntegrityFixtureIndex(ControlsIntegrityFixturePack.model_validate(value))


@pytest.mark.parametrize("container", [iter, list, set], ids=["iterator", "list", "set"])
@pytest.mark.parametrize("contradictory", [False, True], ids=["valid_rows", "contradictory_row"])
@pytest.mark.parametrize("nested", [False, True], ids=["typed_pack", "snapshot_in_mapping"])
def test_revalidation_does_not_consume_or_coerce_copied_rows(controls, container, contradictory, nested):
    data, _, _ = controls
    pack = ControlsIntegrityFixturePack.model_validate(data)
    if contradictory:
        pack = _replace_failed_row(pack, {"reason_codes": (ReasonCode.CONTROL_ROW_DEGRADED,), "is_row_degraded": False})
    snapshot = pack.snapshots[0]
    rows = container(snapshot.rows)
    copied = snapshot.model_copy(update={"rows": rows})
    unsafe = pack.model_copy(update={"snapshots": (copied,)})
    _assert_index_rejects(unsafe)
    _assert_revalidation_and_index_reject({**data, "snapshots": [copied]} if nested else unsafe)
    if container is iter:
        assert tuple(rows) == snapshot.rows


@pytest.mark.parametrize("field", ["calendar", "snapshots", "service_version"])
def test_revalidation_does_not_repair_typed_pack_fields(controls, field):
    pack = ControlsIntegrityFixturePack.model_validate(controls[0])
    value = pack.service_version.encode() if field == "service_version" else list(getattr(pack, field))
    unsafe = pack.model_copy(update={field: value})
    _assert_index_rejects(unsafe)
    _assert_revalidation_and_index_reject(unsafe)


def test_typed_row_in_snapshot_mapping_keeps_its_reason_iterator_on_rejection(controls):
    data, row, _ = controls
    record = NormalizedControlRecord(**row)
    reasons = iter(record.reason_codes)
    data["snapshots"][0]["rows"] = [record.model_copy(update={"reason_codes": reasons})]
    _assert_revalidation_and_index_reject(data)
    assert tuple(reasons) == record.reason_codes


def test_valid_serialized_and_typed_packs_keep_all_rows_on_retry(controls):
    data, _, _ = controls
    pack = ControlsIntegrityFixturePack.model_validate_json(json.dumps(data))
    assert len(pack.snapshots[0].rows) == 5
    typed_rows = {**data["snapshots"][0], "rows": list(pack.snapshots[0].rows)}
    for source in (data, {**data, "snapshots": [typed_rows]}, {**data, "snapshots": list(pack.snapshots)}, pack):
        assert ControlsIntegrityFixturePack.model_validate(source).build_index().pack == pack
        assert ControlsIntegrityFixtureIndex(ControlsIntegrityFixturePack.model_validate(source)).pack == pack


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"check_state": "PASS", "reason_codes": [], "evidence_refs": [], "is_row_degraded": True}, "PASS"),
        ({"reason_codes": []}, "reason_codes"),
        ({"reason_codes": ["RECONCILIATION_FAIL", "FRESHNESS_FAIL"]}, "inconsistent"),
    ],
    ids=["degraded_pass", "reasonless_failure", "mismatched_code"],
)
def test_contradictory_rows_are_rejected_by_the_loader(controls, tmp_path, change, match):
    data, row, validator = controls
    row.update(change)
    _assert_serialized_pack_rejected(data, validator, tmp_path, match)


@pytest.mark.parametrize("value", ["", "   "], ids=["empty", "whitespace"])
@pytest.mark.parametrize("field", [*EXACT_IDENTIFIERS, "calendar_basis"])
def test_blank_identifiers_are_rejected_at_every_serialized_boundary(controls, tmp_path, field, value):
    data, row, validator = controls
    validator.validate(data)
    _set_identifier(data, row, field, value)
    _assert_serialized_pack_rejected(data, validator, tmp_path, field.removeprefix("row_"))


@pytest.mark.parametrize("padded", [" ID", "ID ", "ID\n"], ids=["leading_space", "trailing_space", "trailing_newline"])
@pytest.mark.parametrize("field", EXACT_IDENTIFIERS)
def test_padded_identifiers_are_rejected_not_stripped(controls, tmp_path, field, padded):
    data, row, validator = controls
    # Pad the row's real identifier, so stripping it would match its snapshot.
    padded = padded.replace("ID", row["snapshot_id"])
    _set_identifier(data, row, field, padded.strip())
    validator.validate(data)
    ControlsIntegrityFixturePack.model_validate(data)
    _set_identifier(data, row, field, padded)
    _assert_serialized_pack_rejected(data, validator, tmp_path, "leading or trailing whitespace")


def test_padded_calendar_basis_is_accepted(controls, tmp_path):
    data, _, validator = controls
    data["calendar_basis"] = f" {data['calendar_basis']}\n"
    validator.validate(data)
    for pack in (ControlsIntegrityFixturePack.model_validate(data), _load(data, tmp_path)):
        assert pack.build_index().pack.calendar_basis == data["calendar_basis"]


def test_typed_record_still_strips_snapshot_id(controls):
    _, row, _ = controls
    exact = row["snapshot_id"]
    row["snapshot_id"] = f" {exact}\n"
    assert NormalizedControlRecord(**row).snapshot_id == exact


@pytest.mark.parametrize(
    "change",
    [
        {"reason_codes": (ReasonCode.LINEAGE_FAIL,)},
        {"check_state": CheckState.PASS},
        {"is_row_degraded": True, "reason_codes": (ReasonCode.RECONCILIATION_FAIL, ReasonCode.CONTROL_ROW_DEGRADED)},
        {"is_row_degraded": False, "reason_codes": (ReasonCode.CONTROL_ROW_DEGRADED, ReasonCode.RECONCILIATION_FAIL)},
        {"reason_codes": (ReasonCode.RECONCILIATION_FAIL, ReasonCode.RECONCILIATION_FAIL)},
        {"check_state": "FAIL"},
        {"check_type": "RECONCILIATION"},
        {"measure_type": "VAR_1D_99"},
        {"reason_codes": ("RECONCILIATION_FAIL",)},
        {"snapshot_id": "   "},
        {"snapshot_id": " SNAP-2026-01-06"},
        {"snapshot_id": "SNAP-2026-01-06\n"},
    ],
    ids=[
        "mismatched_code",
        "failure_changed_to_pass",
        "unsorted_codes",
        "unflagged_degraded_code",
        "duplicate_codes",
        "plain_string_state",
        "plain_string_check_type",
        "plain_string_measure",
        "plain_string_reason",
        "blank_snapshot_id",
        "padded_snapshot_id",
        "trailing_newline_snapshot_id",
    ],
)
def test_index_rejects_invalid_typed_row_copies(controls, change):
    pack = ControlsIntegrityFixturePack.model_validate(controls[0])
    _assert_index_rejects(_replace_failed_row(pack, change))


@pytest.mark.parametrize(
    "container",
    [set, frozenset, lambda refs: (ref for ref in refs), lambda refs: dict.fromkeys(refs).keys()],
    ids=["set", "frozenset", "generator", "dict_keys"],
)
def test_index_rejects_typed_evidence_containers(controls, container):
    pack = ControlsIntegrityFixturePack.model_validate(controls[0])
    refs = next(row.evidence_refs for row in pack.snapshots[0].rows if row.check_state == CheckState.FAIL)
    _assert_index_rejects(_replace_failed_row(pack, {"evidence_refs": container(refs)}))


@pytest.mark.parametrize("value", ["   ", " ID", "ID ", "ID\n"], ids=["blank", "leading_space", "trailing_space", "trailing_newline"])
@pytest.mark.parametrize("field", ["service_version", "data_version", "snapshot_id"])
def test_index_rejects_blank_and_padded_typed_pack_identifiers(controls, field, value):
    pack = ControlsIntegrityFixturePack.model_validate(controls[0])
    if field == "snapshot_id":
        snapshot = pack.snapshots[0]
        # Pad the rows as well, so agreement between snapshot and rows cannot hide it.
        rows = tuple(row.model_copy(update={"snapshot_id": value}) for row in snapshot.rows)
        for held_rows in (rows, ()):
            padded = snapshot.model_copy(update={"snapshot_id": value, "rows": held_rows})
            _assert_index_rejects(pack.model_copy(update={"snapshots": (padded,)}))
    else:
        _assert_index_rejects(pack.model_copy(update={field: value}))


def test_index_rejects_blank_typed_calendar_basis(controls):
    pack = ControlsIntegrityFixturePack.model_validate(controls[0])
    _assert_index_rejects(pack.model_copy(update={"calendar_basis": "   "}))


def test_saved_pack_with_invalid_row_raises_under_the_current_version(controls, tmp_path):
    data, row, _ = controls
    assert data["service_version"] == "controls-integrity-fixture-pack-v1"
    _load(data, tmp_path).build_index()
    row["reason_codes"] = ["RECONCILIATION_WARN"]
    with pytest.raises(ValueError, match="inconsistent"):
        _load(data, tmp_path)
