"""Unit tests for ``get_integrity_assessment`` (WI-2.1.3)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from unittest.mock import patch

import pytest

from src.modules.controls_integrity import (
    REQUIRED_CHECK_ORDER,
    get_integrity_assessment,
    validate_assessment,
)
from src.modules.controls_integrity.contracts import (
    AssessmentStatus,
    CheckState,
    CheckType,
    FalseSignalRisk,
    IntegrityAssessment,
    ReasonCode,
    TrustState,
)
from src.modules.controls_integrity.fixtures import (
    ControlsIntegrityFixturePack,
    build_controls_integrity_fixture_index,
    resolve_default_controls_integrity_fixture_path,
)
from src.modules.controls_integrity.fixtures.loader import FIXTURE_PATH_ENV_VAR
from src.modules.controls_integrity.service import _default_controls_fixture_index
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared import ServiceError

D_02 = date(2026, 1, 2)
D_05 = date(2026, 1, 5)
D_06 = date(2026, 1, 6)
D_08 = date(2026, 1, 8)
D_09 = date(2026, 1, 9)


def firm_grp() -> NodeRef:
    return NodeRef(
        hierarchy_scope=HierarchyScope.TOP_OF_HOUSE,
        legal_entity_id=None,
        node_level=NodeLevel.FIRM,
        node_id="FIRM_GRP",
        node_name="Firm Group",
    )


def division_toh() -> NodeRef:
    return NodeRef(
        hierarchy_scope=HierarchyScope.TOP_OF_HOUSE,
        legal_entity_id=None,
        node_level=NodeLevel.DIVISION,
        node_id="DIV_GM",
        node_name="Global Markets",
    )


def division_le(legal_entity_id: str) -> NodeRef:
    return NodeRef(
        hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
        legal_entity_id=legal_entity_id,
        node_level=NodeLevel.DIVISION,
        node_id="DIV_GM",
        node_name="Global Markets",
    )


def book_new_issues() -> NodeRef:
    return NodeRef(
        hierarchy_scope=HierarchyScope.TOP_OF_HOUSE,
        legal_entity_id=None,
        node_level=NodeLevel.BOOK,
        node_id="BOOK_NEW_ISSUES",
        node_name="New Issues",
    )


@pytest.fixture
def risk_index():
    return build_fixture_index()


@pytest.fixture
def controls_index():
    return build_controls_integrity_fixture_index()


def test_trusted_all_pass(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        firm_grp(),
        MeasureType.VAR_1D_99,
        D_02,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert isinstance(out, IntegrityAssessment)
    assert out.trust_state == TrustState.TRUSTED
    assert out.false_signal_risk == FalseSignalRisk.LOW
    assert out.assessment_status == AssessmentStatus.OK
    assert out.blocking_reason_codes == ()
    assert out.cautionary_reason_codes == ()
    assert [c.check_type for c in out.check_results] == list(REQUIRED_CHECK_ORDER)
    assert all(c.check_state == CheckState.PASS for c in out.check_results)
    assert out.snapshot_id == "SNAP-2026-01-02"
    assert out.generated_at.isoformat() == "2026-01-02T18:00:00+00:00"


def test_caution_single_warn(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_05,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.CAUTION
    assert out.false_signal_risk == FalseSignalRisk.MEDIUM
    assert out.assessment_status == AssessmentStatus.OK
    assert out.blocking_reason_codes == ()
    assert out.cautionary_reason_codes == (ReasonCode.COMPLETENESS_WARN,)


def test_blocked_single_fail(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_06,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.BLOCKED
    assert out.false_signal_risk == FalseSignalRisk.HIGH
    assert out.assessment_status == AssessmentStatus.OK
    assert out.blocking_reason_codes == (ReasonCode.RECONCILIATION_FAIL,)
    assert out.cautionary_reason_codes == ()


def test_unresolved_upstream_unknown_lineage(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_08,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.UNRESOLVED
    assert out.false_signal_risk == FalseSignalRisk.UNKNOWN
    assert out.assessment_status == AssessmentStatus.DEGRADED
    lineage = next(c for c in out.check_results if c.check_type == CheckType.LINEAGE)
    assert lineage.check_state == CheckState.UNKNOWN
    assert ReasonCode.CHECK_RESULT_MISSING in lineage.reason_codes


def test_degraded_row_caution(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_09,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.CAUTION
    assert out.assessment_status == AssessmentStatus.DEGRADED
    fresh = next(c for c in out.check_results if c.check_type == CheckType.FRESHNESS)
    assert fresh.check_state == CheckState.WARN
    assert ReasonCode.CONTROL_ROW_DEGRADED in fresh.reason_codes
    assert ReasonCode.FRESHNESS_WARN in fresh.reason_codes


def test_missing_snapshot(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        firm_grp(),
        MeasureType.VAR_1D_99,
        D_02,
        snapshot_id="SNAP-NOT-THERE",
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert isinstance(out, ServiceError)
    assert out.status_code == "MISSING_SNAPSHOT"


def test_missing_node(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_le("LE-UK-BANK"),
        MeasureType.VAR_1D_99,
        D_02,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert isinstance(out, ServiceError)
    assert out.status_code == "MISSING_NODE"


def test_missing_control_context(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        book_new_issues(),
        MeasureType.VAR_1D_99,
        D_08,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert isinstance(out, ServiceError)
    assert out.status_code == "MISSING_CONTROL_CONTEXT"


def test_snapshot_date_mismatch_raises(risk_index, controls_index) -> None:
    with pytest.raises(ValueError, match="as_of_date"):
        get_integrity_assessment(
            firm_grp(),
            MeasureType.VAR_1D_99,
            D_05,
            snapshot_id="SNAP-2026-01-02",
            risk_fixture_index=risk_index,
            controls_fixture_index=controls_index,
        )


def test_blank_snapshot_id_raises(risk_index, controls_index) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        get_integrity_assessment(
            firm_grp(),
            MeasureType.VAR_1D_99,
            D_02,
            snapshot_id="   ",
            risk_fixture_index=risk_index,
            controls_fixture_index=controls_index,
        )


def test_partial_missing_check(risk_index, controls_index, monkeypatch: pytest.MonkeyPatch) -> None:
    orig = controls_index.get_record

    def _patched(nr, mt, d, sid, ct):
        if ct == CheckType.LINEAGE:
            return None
        return orig(nr, mt, d, sid, ct)

    monkeypatch.setattr(controls_index, "get_record", _patched)

    out = get_integrity_assessment(
        firm_grp(),
        MeasureType.VAR_1D_99,
        D_02,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.UNRESOLVED
    assert out.assessment_status == AssessmentStatus.DEGRADED
    lineage = next(c for c in out.check_results if c.check_type == CheckType.LINEAGE)
    assert lineage.check_state == CheckState.UNKNOWN
    assert lineage.reason_codes == (ReasonCode.CHECK_RESULT_MISSING,)


def test_missing_evidence_degrades_warn(risk_index, controls_index, monkeypatch: pytest.MonkeyPatch) -> None:
    orig = controls_index.get_record
    base = orig(
        firm_grp(),
        MeasureType.VAR_1D_99,
        D_02,
        "SNAP-2026-01-02",
        CheckType.FRESHNESS,
    )
    assert base is not None
    degraded_row = base.model_copy(
        update={
            "check_state": CheckState.WARN,
            "reason_codes": (ReasonCode.FRESHNESS_WARN,),
            "evidence_refs": (),
        }
    )

    def _patched(nr, mt, d, sid, ct):
        if ct == CheckType.FRESHNESS:
            return degraded_row
        return orig(nr, mt, d, sid, ct)

    monkeypatch.setattr(controls_index, "get_record", _patched)

    out = get_integrity_assessment(
        firm_grp(),
        MeasureType.VAR_1D_99,
        D_02,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.CAUTION
    assert out.assessment_status == AssessmentStatus.DEGRADED
    fresh = next(c for c in out.check_results if c.check_type == CheckType.FRESHNESS)
    assert ReasonCode.EVIDENCE_REF_MISSING in fresh.reason_codes


def test_evidence_future_as_of_degrades(risk_index, controls_index, monkeypatch: pytest.MonkeyPatch) -> None:
    orig = controls_index.get_record
    base = orig(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_05,
        "SNAP-2026-01-05",
        CheckType.COMPLETENESS,
    )
    assert base is not None
    ref = base.evidence_refs[0].model_copy(update={"source_as_of_date": date(2026, 2, 1)})
    row = base.model_copy(update={"evidence_refs": (ref,)})

    def _patched(nr, mt, d, sid, ct):
        if ct == CheckType.COMPLETENESS:
            return row
        return orig(nr, mt, d, sid, ct)

    monkeypatch.setattr(controls_index, "get_record", _patched)

    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_05,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.assessment_status == AssessmentStatus.DEGRADED
    comp = next(c for c in out.check_results if c.check_type == CheckType.COMPLETENESS)
    assert ReasonCode.EVIDENCE_REF_MISSING in comp.reason_codes
    assert not comp.evidence_refs


def test_reason_codes_sorted_and_deduplicated(risk_index, controls_index, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two WARN checks with overlapping codes → single sorted cautionary union."""
    orig = controls_index.get_record
    d = D_06

    def _patched(nr, mt, dd, snapshot_id, ct):
        if nr.node_id != "DIV_GM":
            return orig(nr, mt, dd, snapshot_id, ct)
        if ct == CheckType.RECONCILIATION:
            base = orig(nr, mt, dd, snapshot_id, ct)
            assert base is not None
            return base.model_copy(
                update={
                    "check_state": CheckState.PASS,
                    "reason_codes": (),
                    "evidence_refs": (),
                }
            )
        if ct in (CheckType.FRESHNESS, CheckType.COMPLETENESS):
            template = orig(division_toh(), MeasureType.VAR_1D_99, dd, snapshot_id, CheckType.RECONCILIATION)
            assert template is not None
            refs = template.evidence_refs
            base_row = orig(nr, mt, dd, snapshot_id, ct)
            assert base_row is not None
            code = ReasonCode.FRESHNESS_WARN if ct == CheckType.FRESHNESS else ReasonCode.COMPLETENESS_WARN
            return base_row.model_copy(
                update={
                    "check_state": CheckState.WARN,
                    "reason_codes": tuple(sorted((code, ReasonCode.CONTROL_ROW_DEGRADED), key=lambda reason: reason.value)),
                    "evidence_refs": refs,
                    "is_row_degraded": True,
                }
            )
        return orig(nr, mt, dd, snapshot_id, ct)

    monkeypatch.setattr(controls_index, "get_record", _patched)

    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        d,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert out.trust_state == TrustState.CAUTION
    codes = out.cautionary_reason_codes
    assert codes == tuple(sorted(set(codes), key=lambda x: x.value))
    assert codes.count(ReasonCode.CONTROL_ROW_DEGRADED) == 1


def test_check_results_stable_ordering(risk_index, controls_index) -> None:
    out = get_integrity_assessment(
        division_toh(),
        MeasureType.VAR_1D_99,
        D_05,
        risk_fixture_index=risk_index,
        controls_fixture_index=controls_index,
    )
    assert not isinstance(out, ServiceError)
    assert [c.check_type for c in out.check_results] == list(REQUIRED_CHECK_ORDER)


@pytest.mark.parametrize("node, day", [(firm_grp(), D_02), *((division_toh(), d) for d in (D_05, D_06, D_08, D_09))])
def test_validate_real_checks_without_retrieving_or_emitting_again(node, day, controls_index):
    result = get_integrity_assessment(node, MeasureType.VAR_1D_99, day, controls_fixture_index=controls_index)
    assert isinstance(result, IntegrityAssessment)
    with (
        patch("src.modules.controls_integrity.service.emit_operation") as emit,
        patch("src.modules.controls_integrity.service._default_controls_fixture_index") as default,
    ):
        validate_assessment(result)
        validate_assessment(result, controls_fixture_index=controls_index)
    emit.assert_not_called()
    default.assert_not_called()


@pytest.mark.parametrize(
    ("day", "changes"),
    [
        (D_06, {"trust_state": TrustState.TRUSTED}),
        (D_06, {"false_signal_risk": FalseSignalRisk.LOW}),
        (D_06, {"blocking_reason_codes": ()}),
        (D_05, {"cautionary_reason_codes": ()}),
        (D_05, {"assessment_status": AssessmentStatus.DEGRADED}),
        (D_08, {"assessment_status": AssessmentStatus.OK}),
    ],
)
def test_saved_control_claims_must_agree_with_checks(day, changes, controls_index):
    result = get_integrity_assessment(division_toh(), MeasureType.VAR_1D_99, day, controls_fixture_index=controls_index)
    revised = IntegrityAssessment.model_validate({**result.model_dump(), **changes})
    for index in (None, controls_index):
        with pytest.raises(ValueError, match="control assessment"):
            validate_assessment(revised, controls_fixture_index=index)


def test_check_evidence_dates_and_live_source_identity(controls_index):
    result = get_integrity_assessment(division_toh(), MeasureType.VAR_1D_99, D_06, controls_fixture_index=controls_index)
    data = result.model_dump()
    ref = data["check_results"][3]["evidence_refs"][0]
    ref["evidence_id"] = "alternative"
    changed = IntegrityAssessment.model_validate(data)
    validate_assessment(changed)
    with pytest.raises(ValueError, match="pinned records"):
        validate_assessment(changed, controls_fixture_index=controls_index)
    ref["source_as_of_date"] = D_09
    with pytest.raises(ValueError, match="dated after"):
        validate_assessment(IntegrityAssessment.model_validate(data))


def test_pinned_row_flag_and_version_are_checked(controls_index):
    result = get_integrity_assessment(division_toh(), MeasureType.VAR_1D_99, D_09, controls_fixture_index=controls_index)
    for changes in ({"assessment_status": AssessmentStatus.OK}, {"data_version": "other"}, {"service_version": "other"}, {"snapshot_id": "other"}):
        with pytest.raises(ValueError, match="pinned"):
            validate_assessment(result.model_copy(update=changes), controls_fixture_index=controls_index)


def test_exported_from_package() -> None:
    from src.modules import controls_integrity

    assert hasattr(controls_integrity, "get_integrity_assessment")


USABLE_REF = {"evidence_type": "CONTROL_LOG", "evidence_id": "USABLE", "source_as_of_date": "2026-01-02"}
UNDATED_REF = {"evidence_type": "CONTROL_LOG", "evidence_id": "UNDATED"}
LATE_REF = {"evidence_type": "CONTROL_LOG", "evidence_id": "LATE", "source_as_of_date": "2026-01-07"}


def _pack_data():
    return json.loads(resolve_default_controls_integrity_fixture_path().read_text(encoding="utf-8"))


def _index_with_reconciliation(**changes):
    """Index the 6 January division target with a changed, or removed, RECONCILIATION row."""
    data = _pack_data()
    snapshot = next(s for s in data["snapshots"] if s["as_of_date"] == D_06.isoformat())
    row = next(r for r in snapshot["rows"] if r["check_type"] == "RECONCILIATION")
    if changes:
        row.update(changes)
    else:
        snapshot["rows"].remove(row)
    return ControlsIntegrityFixturePack.model_validate(data).build_index()


def _assess_reconciliation(index):
    result = get_integrity_assessment(division_toh(), MeasureType.VAR_1D_99, D_06, controls_fixture_index=index)
    assert isinstance(result, IntegrityAssessment)
    return result, next(c for c in result.check_results if c.check_type == CheckType.RECONCILIATION)


def _assert_valid_in_both_modes(result, index):
    before = result.model_dump_json()
    assert validate_assessment(result) is None
    assert validate_assessment(result, controls_fixture_index=index) is None
    assert result.model_dump_json() == before


@pytest.fixture(params=[("RECONCILIATION_WARN", "inconsistent"), ("CONTROL_ROW_DEGRADED", "is_row_degraded")], ids=["wrong_state", "false_flag"])
def invalid_default_pack(tmp_path, monkeypatch, request):
    """Point the default controls pack at one invalid row, without leaking the cache."""
    code, error = request.param
    data = _pack_data()
    row = next(r for s in data["snapshots"] for r in s["rows"] if r["check_state"] == "FAIL")
    row.update(reason_codes=[code], is_row_degraded=False)
    path = tmp_path / "invalid_controls.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv(FIXTURE_PATH_ENV_VAR, str(path))
    _default_controls_fixture_index.cache_clear()
    yield error
    _default_controls_fixture_index.cache_clear()


@pytest.mark.parametrize(
    ("node", "day", "snapshot_id", "valid_pack_outcome"),
    [
        (firm_grp(), D_02, "SNAP-NOT-THERE", "MISSING_SNAPSHOT"),
        (division_le("LE-UK-BANK"), D_02, None, "MISSING_NODE"),
        (book_new_issues(), D_08, None, "MISSING_CONTROL_CONTEXT"),
        (firm_grp(), D_05, "SNAP-2026-01-02", "DATE_MISMATCH"),
        (firm_grp(), D_02, None, "OK"),
    ],
)
def test_invalid_default_pack_raises_before_any_other_outcome(node, day, snapshot_id, valid_pack_outcome, controls_index, invalid_default_pack):
    request = (node, MeasureType.VAR_1D_99, day, snapshot_id)
    if valid_pack_outcome == "DATE_MISMATCH":
        with pytest.raises(ValueError, match="as_of_date"):
            get_integrity_assessment(*request, controls_fixture_index=controls_index)
    else:
        outcome = get_integrity_assessment(*request, controls_fixture_index=controls_index)
        assert (outcome.status_code if isinstance(outcome, ServiceError) else outcome.assessment_status) == valid_pack_outcome

    with pytest.raises(ValueError, match=invalid_default_pack):
        get_integrity_assessment(*request)


def test_blank_snapshot_argument_precedes_invalid_default_pack(invalid_default_pack):
    with pytest.raises(ValueError, match="snapshot_id must be non-empty when provided"):
        get_integrity_assessment(firm_grp(), MeasureType.VAR_1D_99, D_02, "   ")


@pytest.mark.parametrize(
    ("state", "code"),
    [("WARN", "RECONCILIATION_WARN"), ("FAIL", "RECONCILIATION_FAIL"), ("UNKNOWN", "CHECK_RESULT_MISSING")],
)
def test_late_evidence_is_omitted_and_usable_evidence_kept(state, code):
    index = _index_with_reconciliation(check_state=state, reason_codes=[code], evidence_refs=[LATE_REF])
    result, check = _assess_reconciliation(index)
    assert check.check_state == state
    assert set(check.reason_codes) == {ReasonCode(code), ReasonCode.EVIDENCE_REF_MISSING}
    assert check.evidence_refs == ()
    assert result.assessment_status == AssessmentStatus.DEGRADED
    _assert_valid_in_both_modes(result, index)

    index = _index_with_reconciliation(check_state=state, reason_codes=[code], evidence_refs=[LATE_REF, USABLE_REF, UNDATED_REF])
    result, check = _assess_reconciliation(index)
    assert check.check_state == state
    assert check.reason_codes == (ReasonCode(code),)
    assert [ref.evidence_id for ref in check.evidence_refs] == ["USABLE", "UNDATED"]
    # UNKNOWN always degrades; WARN and FAIL still have complete evidence.
    assert result.assessment_status == (AssessmentStatus.DEGRADED if state == "UNKNOWN" else AssessmentStatus.OK)
    _assert_valid_in_both_modes(result, index)


@pytest.mark.parametrize("state", ["WARN", "FAIL"])
@pytest.mark.parametrize("flag", [False, True], ids=["clean", "degraded"])
def test_saved_status_follows_degraded_reason_with_complete_evidence(state, flag):
    codes = [f"RECONCILIATION_{state}"]
    if flag:
        codes.insert(0, "CONTROL_ROW_DEGRADED")
    index = _index_with_reconciliation(check_state=state, reason_codes=codes, evidence_refs=[USABLE_REF], is_row_degraded=flag)
    result, check = _assess_reconciliation(index)
    expected_codes = tuple(ReasonCode(code) for code in codes)
    assert check.check_state == state
    assert check.reason_codes == expected_codes
    assert [ref.evidence_id for ref in check.evidence_refs] == ["USABLE"]
    assert result.trust_state == (TrustState.BLOCKED if state == "FAIL" else TrustState.CAUTION)
    assert result.blocking_reason_codes == (expected_codes if state == "FAIL" else ())
    assert result.cautionary_reason_codes == (expected_codes if state == "WARN" else ())
    assert result.assessment_status == (AssessmentStatus.DEGRADED if flag else AssessmentStatus.OK)
    saved = IntegrityAssessment.model_validate_json(result.model_dump_json())
    _assert_valid_in_both_modes(saved, index)
    wrong_status = AssessmentStatus.OK if flag else AssessmentStatus.DEGRADED
    changed = saved.model_copy(update={"assessment_status": wrong_status})
    for source in (None, index):
        with pytest.raises(ValueError, match="control assessment"):
            validate_assessment(changed, controls_fixture_index=source)


@pytest.mark.parametrize("state", ["WARN", "FAIL", "UNKNOWN"])
def test_validate_accepts_degraded_row_that_omits_its_reason(state):
    code = "CHECK_RESULT_MISSING" if state == "UNKNOWN" else f"RECONCILIATION_{state}"
    index = _index_with_reconciliation(check_state=state, reason_codes=[code], evidence_refs=[USABLE_REF], is_row_degraded=True)
    result, check = _assess_reconciliation(index)
    assert check.check_state == state
    assert set(check.reason_codes) == {ReasonCode(code), ReasonCode.CONTROL_ROW_DEGRADED}
    assert [ref.evidence_id for ref in check.evidence_refs] == ["USABLE"]
    assert result.assessment_status == AssessmentStatus.DEGRADED
    _assert_valid_in_both_modes(result, index)


def test_validate_accepts_missing_required_check():
    index = _index_with_reconciliation()
    result, check = _assess_reconciliation(index)
    assert check.reason_codes == (ReasonCode.CHECK_RESULT_MISSING,)
    assert result.assessment_status == AssessmentStatus.DEGRADED
    _assert_valid_in_both_modes(result, index)


@pytest.mark.parametrize(
    ("state", "codes", "refs"),
    [
        ("WARN", ["EVIDENCE_REF_MISSING", "RECONCILIATION_WARN"], []),
        ("FAIL", ["EVIDENCE_REF_MISSING", "RECONCILIATION_FAIL"], []),
        ("UNKNOWN", ["CHECK_RESULT_MISSING"], [USABLE_REF]),
        ("WARN", ["CONTROL_ROW_DEGRADED", "EVIDENCE_REF_MISSING", "RECONCILIATION_WARN"], []),
        ("FAIL", ["CONTROL_ROW_DEGRADED", "EVIDENCE_REF_MISSING", "RECONCILIATION_FAIL"], []),
        ("UNKNOWN", ["CONTROL_ROW_DEGRADED", "EVIDENCE_REF_MISSING"], []),
        ("UNKNOWN", ["CHECK_RESULT_MISSING", "CONTROL_ROW_DEGRADED"], []),
        # Without a missing-check or missing-evidence reason, UNKNOWN must carry evidence.
        ("UNKNOWN", ["CONTROL_ROW_DEGRADED"], [USABLE_REF]),
    ],
    ids=[
        "warn_missing_evidence",
        "fail_missing_evidence",
        "unknown_with_evidence",
        "warn_degraded_missing_evidence",
        "fail_degraded_missing_evidence",
        "unknown_degraded_missing_evidence",
        "unknown_degraded_missing_check",
        "unknown_degraded_with_evidence",
    ],
)
def test_missing_evidence_reason_requires_degraded_status(state, codes, refs):
    index = _index_with_reconciliation(check_state=state, reason_codes=codes, evidence_refs=refs, is_row_degraded="CONTROL_ROW_DEGRADED" in codes)
    result, check = _assess_reconciliation(index)
    assert (check.check_state, check.reason_codes) == (state, tuple(ReasonCode(code) for code in codes))
    assert result.assessment_status == AssessmentStatus.DEGRADED
    _assert_valid_in_both_modes(result, index)
    claimed_ok = result.model_copy(update={"assessment_status": AssessmentStatus.OK})
    with pytest.raises(ValueError, match="status contradicts"):
        validate_assessment(claimed_ok)
    with pytest.raises(ValueError, match="pinned records"):
        validate_assessment(claimed_ok, controls_fixture_index=index)


def test_changed_generated_at_is_rejected_in_both_modes(controls_index):
    result, _ = _assess_reconciliation(controls_index)
    changed = result.model_copy(update={"generated_at": result.generated_at + timedelta(seconds=1)})
    for index in (None, controls_index):
        with pytest.raises(ValueError, match="assessment date"):
            validate_assessment(changed, controls_fixture_index=index)


def test_missing_and_reordered_checks_are_rejected_in_both_modes(controls_index):
    result, _ = _assess_reconciliation(controls_index)
    checks = result.check_results
    for changed in (checks[:-1], (checks[1], checks[0], *checks[2:])):
        for index in (None, controls_index):
            with pytest.raises(ValueError, match="missing or out of order"):
                validate_assessment(result.model_copy(update={"check_results": changed}), controls_fixture_index=index)


def test_index_rejects_other_date_snapshot_and_uncontrolled_target(controls_index):
    result, _ = _assess_reconciliation(controls_index)
    other_date = result.model_copy(update={"snapshot_id": "SNAP-2026-01-05"})
    validate_assessment(other_date)
    with pytest.raises(ValueError, match="pinned snapshot"):
        validate_assessment(other_date, controls_fixture_index=controls_index)

    # Matches what missing rows would derive, so only the no-record rule can reject it.
    empty = _index_with_reconciliation()
    unresolved, missing = _assess_reconciliation(empty)
    checks = tuple(missing.model_copy(update={"check_type": kind}) for kind in REQUIRED_CHECK_ORDER)
    uncontrolled = unresolved.model_copy(update={"node_ref": book_new_issues(), "node_level": NodeLevel.BOOK, "check_results": checks})
    validate_assessment(uncontrolled)
    with pytest.raises(ValueError, match="pinned records"):
        validate_assessment(uncontrolled, controls_fixture_index=empty)


def test_saved_assessment_contradictions_raise_on_load_or_validation(controls_index):
    result, _ = _assess_reconciliation(controls_index)
    saved = json.loads(result.model_dump_json())
    validate_assessment(IntegrityAssessment.model_validate_json(json.dumps(saved)), controls_fixture_index=controls_index)

    mismatched = json.loads(json.dumps(saved))
    mismatched["check_results"][3]["reason_codes"] = ["FRESHNESS_FAIL"]
    with pytest.raises(ValueError, match="inconsistent"):
        IntegrityAssessment.model_validate_json(json.dumps(mismatched))

    contradictory = IntegrityAssessment.model_validate_json(json.dumps({**saved, "trust_state": "TRUSTED"}))
    with pytest.raises(ValueError, match="contradicts"):
        validate_assessment(contradictory)


def test_typed_assessment_still_strips_identifiers(controls_index):
    result, _ = _assess_reconciliation(controls_index)
    fields = ("snapshot_id", "data_version", "service_version")
    padded = {field: f" {getattr(result, field)}\n" for field in fields}
    assert IntegrityAssessment(**{**result.model_dump(), **padded}) == result


def test_existing_fixture_assessments_match_the_recorded_baseline(controls_index):
    """The digest was recorded at 7c5de31, before control input validation."""
    targets = dict.fromkeys((s.snapshot_id, s.as_of_date, r.node_ref, r.measure_type) for s in controls_index.pack.snapshots for r in s.rows)
    results = [
        get_integrity_assessment(node, measure, day, snapshot_id, controls_fixture_index=controls_index)
        for snapshot_id, day, node, measure in targets
    ]
    assert len(results) == 11
    text = "\n".join(result.model_dump_json() for result in results)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == "9d1bd0b3e6d2120f15bdf83d36b2c0b20f6577b57a3e8c28a048bbdd86e95124"
