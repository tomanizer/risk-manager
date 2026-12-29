"""v2 result types and the checks on one target's evidence (PRD-5.1-v2 "Result contract")."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from scripts.daily_var_fixtures import CALENDAR, MEASURE, MISSING_BOOK, RATES, build_case
from src.modules.controls_integrity import ReasonCode, get_integrity_assessment
from src.modules.risk_analytics import get_risk_change_profile, get_risk_history
from src.orchestrators.daily_risk_investigation import TargetHandoffEntry
from src.orchestrators.daily_risk_investigation.contracts_v2 import DailyRunResultV2, TargetResultV2
from src.orchestrators.daily_risk_investigation.orchestrator import _derive_run_id
from src.orchestrators.daily_risk_investigation.replay_v2 import PackPin, ReplayManifest, RiskUnit, derive_run_id, pin_inputs
from src.shared import ServiceError
from src.walkers.quant import summarize_change
from src.walkers.time_series import assess_time_series

DAY = CALENDAR[-1]
RUN_ID = "drun_" + "0123456789abcdef" * 4


def _error(code: str) -> ServiceError:
    return ServiceError(operation="test", status_code=code)


@cache
def _evidence(key: str) -> dict[str, Any]:
    case = build_case(key)
    pin, risk = case.snapshot_id, case.risk
    return {
        "node_ref": RATES,
        "assessment": get_integrity_assessment(RATES, MEASURE, DAY, snapshot_id=pin, risk_fixture_index=risk, controls_fixture_index=case.controls),
        "profile": get_risk_change_profile(RATES, MEASURE, DAY, snapshot_id=pin, fixture_index=risk),
        "history": get_risk_history(RATES, MEASURE, CALENDAR[0], DAY, snapshot_id=pin, fixture_index=risk),
        "quant_interpretation": summarize_change(RATES, MEASURE, DAY, snapshot_id=pin, fixture_index=risk),
        "time_series_assessment": assess_time_series(RATES, MEASURE, DAY, snapshot_id=pin, fixture_index=risk),
    }


def _handoff(status: str, **fields: Any) -> TargetHandoffEntry:
    return TargetHandoffEntry(node_ref=RATES, measure_type=MEASURE, handoff_status=status, **fields)  # type: ignore[arg-type]


NO_WALKERS = {"quant_interpretation": None, "time_series_assessment": None, "driver_status": "NOT_ASSESSED"}


def _fields(kind: str) -> dict[str, Any]:
    """Field values for one valid target, with every decision written out from the PRD tables."""
    if kind in ("excluded", "skipped"):
        excluded = kind == "excluded"
        return {
            "node_ref": MISSING_BOOK,
            "outcome": "EXCLUDED" if excluded else "SKIPPED",
            "quality": "UNAVAILABLE",
            "service_error": _error("MISSING_NODE" if excluded else "MISSING_SNAPSHOT"),
            "driver_status": "NOT_ASSESSED",
            "next_action": "RESTORE_TARGET" if excluded else "RESTORE_READINESS",
        }
    ready = {
        **_evidence("jump"),
        "outcome": "ASSESSED",
        "quality": "USABLE",
        "control_handoff": _handoff("READY_FOR_HANDOFF"),
        "handoff_status": "READY_FOR_HANDOFF",
        "driver_status": "UNCONFIRMED",
        "next_action": "REQUEST_ATTRIBUTION",
    }
    failed = {
        "outcome": "FAILED",
        "handoff_status": "HOLD_INVESTIGATION_FAILED",
        "driver_status": "NOT_ASSESSED",
        "next_action": "RETRY_INVESTIGATION",
    }
    changes: dict[str, dict[str, Any]] = {
        "ready": {},
        "held": {
            **_evidence("failed"),
            **NO_WALKERS,
            "control_handoff": _handoff("HOLD_BLOCKING_TRUST", blocking_reason_codes=(ReasonCode.RECONCILIATION_FAIL,)),
            "handoff_status": "HOLD_BLOCKING_TRUST",
            "next_action": "RESOLVE_CONTROLS",
        },
        "unusable": {
            **_evidence("degraded-prior"),
            **NO_WALKERS,
            "quality": "COMPARISON_DEGRADED",
            "handoff_status": "PROCEED_WITH_CAVEAT",
            "next_action": "VALIDATE_COMPARISON",
        },
        "control-error": {
            **failed,
            **NO_WALKERS,
            "assessment": None,
            "service_error": _error("MISSING_CONTROL_CONTEXT"),
            "control_handoff": _handoff("HOLD_INVESTIGATION_FAILED", service_error_status_code="MISSING_CONTROL_CONTEXT"),
        },
        "quant-error": {**failed, "quant_interpretation": None, "quant_service_error": _error("MISSING_NODE")},
        "series-error": {**failed, "time_series_assessment": None, "time_series_service_error": _error("MISSING_NODE")},
    }
    return {**ready, **changes[kind]}


def _run_fields() -> dict[str, Any]:
    case = build_case()
    manifest = pin_inputs(case.risk.pack, case.controls.pack)
    return {
        "run_id": derive_run_id(DAY, case.snapshot_id, (RATES,), MEASURE, RiskUnit.GBP_MILLIONS, None, manifest),
        "as_of_date": DAY,
        "snapshot_id": case.snapshot_id,
        "measure_type": MEASURE,
        "candidate_targets": (RATES,),
        "unit": "GBP_MILLIONS",
        "supersedes_run_id": None,
        "manifest": manifest,
        "profile_dates": CALENDAR,
        "readiness_state": "READY",
        "readiness_reason_codes": (),
        "targets": (TargetResultV2(**_fields("ready")),),
        "assessed_count": 1,
        "terminal_status": "COMPLETED",
        "partial": False,
        "degraded": False,
        "orchestrator_version": "2.0.0",
        "generated_at": datetime(2026, 3, 27, 18, tzinfo=timezone.utc),
    }


def test_result_fields_match_the_prd() -> None:
    assert set(DailyRunResultV2.model_fields) == {
        "run_id",
        "as_of_date",
        "snapshot_id",
        "measure_type",
        "candidate_targets",
        "unit",
        "supersedes_run_id",
        "manifest",
        "profile_dates",
        "readiness_state",
        "readiness_reason_codes",
        "targets",
        "assessed_count",
        "terminal_status",
        "partial",
        "degraded",
        "orchestrator_version",
        "generated_at",
    }
    assert set(TargetResultV2.model_fields) == {
        "node_ref",
        "outcome",
        "quality",
        "assessment",
        "control_handoff",
        "service_error",
        "profile",
        "history",
        "quant_interpretation",
        "quant_service_error",
        "time_series_assessment",
        "time_series_service_error",
        "handoff_status",
        "driver_status",
        "next_action",
    }
    assert set(ReplayManifest.model_fields) == {"risk", "controls", "quant_version", "time_series_version", "orchestrator_version"}
    assert set(PackPin.model_fields) == {"data_version", "service_version", "sha256"}


def test_models_are_frozen_and_reject_unknown_fields() -> None:
    run = DailyRunResultV2(**_run_fields())
    models: tuple[BaseModel, ...] = (run, run.targets[0], run.manifest, run.manifest.risk)
    for model in models:
        values = {name: getattr(model, name) for name in type(model).model_fields}
        name = next(iter(values))
        with pytest.raises(ValidationError, match="frozen"):
            setattr(model, name, values[name])
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            type(model).model_validate({**values, "cause": "unknown"})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("assessed_count", True),
        ("assessed_count", 1.0),
        ("assessed_count", "1"),
        ("partial", 0),
        ("partial", "false"),
        ("degraded", 0),
        ("degraded", "false"),
    ],
)
def test_counts_and_flags_are_strict(field: str, value: object) -> None:
    with pytest.raises(ValidationError, match=field):
        DailyRunResultV2(**{**_run_fields(), field: value})


def test_run_id_field_is_a_complete_run_id() -> None:
    for value in ("degraded-prior", RUN_ID + "\n", RUN_ID[:-1]):
        with pytest.raises(ValidationError, match="run_id"):
            DailyRunResultV2(**{**_run_fields(), "run_id": value})


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        pytest.param(None, True, id="null"),
        # The test derives a real run ID for each of these two labels.
        pytest.param("v1", True, id="v1-run-id"),
        pytest.param("v2", True, id="v2-run-id"),
        pytest.param("", False, id="empty"),
        pytest.param("  ", False, id="blank"),
        pytest.param("degraded-prior", False, id="case-key"),
        pytest.param("drun_xyz", False, id="short"),
        pytest.param(RUN_ID.upper().replace("DRUN", "drun"), False, id="uppercase-hex"),
        pytest.param(RUN_ID + "\n", False, id="trailing-newline"),
        pytest.param("\n" + RUN_ID, False, id="leading-newline"),
        pytest.param(RUN_ID + "0", False, id="65-digits"),
        pytest.param(RUN_ID.encode(), False, id="bytes"),
    ],
)
def test_supersedes_run_id_field(value: object, accepted: bool) -> None:
    fields = _run_fields()
    if value == "v1":
        value = _derive_run_id(DAY, "S", MEASURE, (RATES,))
    elif value == "v2":
        value = derive_run_id(DAY, "S", (RATES,), MEASURE, RiskUnit.GBP_MILLIONS, None, fields["manifest"])
    fields["supersedes_run_id"] = value
    if accepted:
        assert value is None or isinstance(value, str)
        fields["run_id"] = derive_run_id(DAY, fields["snapshot_id"], (RATES,), MEASURE, RiskUnit.GBP_MILLIONS, value, fields["manifest"])
        assert DailyRunResultV2(**fields).supersedes_run_id == value
    else:
        with pytest.raises(ValidationError, match="supersedes_run_id"):
            DailyRunResultV2(**fields)


@pytest.mark.parametrize("kind", ["ready", "held", "unusable", "control-error", "quant-error", "series-error", "excluded", "skipped"])
def test_target_accepts_consistent_evidence(kind: str) -> None:
    fields = _fields(kind)
    target = TargetResultV2(**fields)
    for name, value in fields.items():
        assert getattr(target, name) == value


def _altered(kind: str, name: str, **changes: object) -> dict[str, Any]:
    return {name: _fields(kind)[name].model_copy(update=changes)}


ERROR = _error("MISSING_NODE")
REJECTIONS: list[tuple[str, str, dict[str, Any], str]] = [
    ("quant-result-and-error", "ready", {"quant_service_error": ERROR}, "both a result and an error"),
    ("series-result-and-error", "ready", {"time_series_service_error": ERROR}, "both a result and an error"),
    ("failed-without-error", "ready", {"outcome": "FAILED"}, "outcome must reflect"),
    ("assessed-with-control-error", "control-error", {"outcome": "ASSESSED"}, "outcome must reflect"),
    ("assessed-with-quant-error", "quant-error", {"outcome": "ASSESSED"}, "outcome must reflect"),
    ("assessed-with-series-error", "series-error", {"outcome": "ASSESSED"}, "outcome must reflect"),
    ("no-profile", "held", {"profile": None}, "require a profile"),
    ("no-history", "held", {"history": None}, "require a profile"),
    ("no-control-handoff", "held", {"control_handoff": None}, "require a profile"),
    ("no-assessment", "held", {"assessment": None}, "exactly one control assessment or control service error"),
    ("assessment-and-control-error", "held", {"service_error": ERROR}, "exactly one control assessment or control service error"),
    ("selected-quality-unavailable", "held", {"quality": "UNAVAILABLE"}, "unavailable quality"),
    ("excluded-without-error", "excluded", {"service_error": None}, "blocking or missing-node service error"),
    ("excluded-for-snapshot", "excluded", {"service_error": _error("MISSING_SNAPSHOT")}, "blocking or missing-node service error"),
    ("skipped-for-node", "skipped", {"service_error": ERROR}, "blocking or missing-node service error"),
    ("excluded-quality", "excluded", {"quality": "USABLE"}, "unavailable quality"),
    *(
        (f"excluded-with-{name}", "excluded", {name: value}, "unselected targets carry only")
        for name, value in {**_evidence("jump"), "control_handoff": _handoff("READY_FOR_HANDOFF"), "quant_service_error": ERROR}.items()
        if name != "node_ref"
    ),
    ("skipped-with-series-error", "skipped", {"time_series_service_error": ERROR}, "unselected targets carry only"),
    ("altered-assessment", "ready", _altered("ready", "assessment", trust_state="CAUTION"), "control assessment contradicts"),
    ("handoff-status", "ready", _altered("ready", "control_handoff", handoff_status="PROCEED_WITH_CAVEAT"), "control handoff contradicts"),
    ("handoff-codes", "held", _altered("held", "control_handoff", blocking_reason_codes=()), "control handoff contradicts"),
    ("handoff-target", "ready", _altered("ready", "control_handoff", node_ref=MISSING_BOOK), "control handoff contradicts"),
    ("handoff-released", "held", {"control_handoff": _handoff("READY_FOR_HANDOFF")}, "control handoff contradicts"),
    ("quant-on-hold", "held", {"quant_interpretation": _evidence("failed")["quant_interpretation"]}, "ineligible target"),
    ("series-error-on-hold", "held", {"time_series_service_error": ERROR}, "ineligible target"),
    ("series-on-unusable", "unusable", {"time_series_assessment": _evidence("degraded-prior")["time_series_assessment"]}, "ineligible target"),
    ("no-quant-outcome", "ready", {"quant_interpretation": None}, "both analytical outcomes"),
    ("no-series-outcome", "ready", {"time_series_assessment": None}, "both analytical outcomes"),
    ("other-quant-profile", "ready", {"quant_interpretation": _evidence("flat")["quant_interpretation"]}, "match the target profile"),
    ("other-series-profile", "ready", {"time_series_assessment": _evidence("flat")["time_series_assessment"]}, "match the target profile"),
    (
        "quant-handoff",
        "ready",
        {**_altered("ready", "quant_interpretation", significance="LOW"), "next_action": "REVIEW_MOVE"},
        "Quant interpretation does not follow",
    ),
    ("series-handoff", "ready", _altered("ready", "time_series_assessment", current_z_score=None), "Time Series assessment does not follow"),
    (
        "series-handoff-when-quant-failed",
        "quant-error",
        _altered("ready", "time_series_assessment", walker_version="old"),
        "Time Series assessment does not follow",
    ),
    ("final-handoff", "ready", {"handoff_status": "PROCEED_WITH_CAVEAT"}, "final handoff contradicts"),
    ("final-handoff-missing", "ready", {"handoff_status": None}, "final handoff contradicts"),
    ("final-handoff-releases-hold", "held", {"handoff_status": "READY_FOR_HANDOFF"}, "final handoff contradicts"),
    ("final-handoff-unselected", "excluded", {"handoff_status": "READY_FOR_HANDOFF"}, "final handoff contradicts"),
    ("driver", "ready", {"driver_status": "NOT_ASSESSED"}, "driver status contradicts"),
    ("driver-on-hold", "held", {"driver_status": "UNCONFIRMED"}, "driver status contradicts"),
    ("driver-unselected", "excluded", {"driver_status": "UNCONFIRMED"}, "driver status contradicts"),
    ("action", "ready", {"next_action": "REVIEW_MOVE"}, "next action contradicts"),
    ("attribution-on-hold", "held", {"next_action": "REQUEST_ATTRIBUTION"}, "next action contradicts"),
    ("action-unselected", "excluded", {"next_action": "RESTORE_READINESS"}, "next action contradicts"),
]


@pytest.mark.parametrize(("kind", "changes", "message"), [pytest.param(*row[1:], id=row[0]) for row in REJECTIONS])
def test_target_rejects_contradictory_evidence(kind: str, changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        TargetResultV2(**{**_fields(kind), **changes})


def test_new_modules_import_no_retrieval_walker_entry_point_or_telemetry() -> None:
    package = Path(__file__).resolve().parents[4] / "src/orchestrators/daily_risk_investigation"
    forbidden = ("get_", "load_", "build_", "resolve_", "summarize_change", "assess_", "emit_", "timer_start", "start_daily_run", "scripts")
    for name in ("contracts_v2", "policy_v2", "replay_v2"):
        tree = ast.parse((package / f"{name}.py").read_text(encoding="utf-8"))
        imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        names = [alias.name for node in imports for alias in node.names]
        names += [node.module or "" for node in imports if isinstance(node, ast.ImportFrom)]
        assert names
        assert not [item for item in names if item.startswith(forbidden) or "telemetry" in item]
