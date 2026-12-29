"""Saved daily results and replay through the public v2 API (PRD-5.1-v2, WI-5.1.8)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import UserDict, deque
from datetime import date
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from scripts.daily_var_fixtures import CALENDAR, CASE_LABELS, MISSING_BOOK, RATES, build_case
from src.modules.controls_integrity import ControlsIntegrityFixturePack
from src.modules.risk_analytics.contracts import MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import FixtureIndex, RiskSummaryFixturePack
from src.orchestrators import daily_risk_investigation as daily
from src.orchestrators.daily_risk_investigation import DailyRunResultV2, ReplayManifest, RiskUnit, replay_v2, start_daily_run_v2, v2
from src.shared import ServiceError

WALKERS = {
    "quant_version": ("quant_interpretation", "summarize_change", "Quant"),
    "time_series_version": ("time_series_assessment", "assess_time_series", "Time Series"),
}
COPIES = ("profile", "quant_interpretation", "time_series_assessment")
RUN_ID = "drun_" + "0123456789abcdef" * 4
ERROR = ServiceError(operation="get_risk_change_profile", status_code="MISSING_SNAPSHOT")
Saved = dict[str, Any]


def _run(key: str = "jump", **overrides: Any) -> DailyRunResultV2:
    case = build_case(key)
    request: dict[str, Any] = {
        "as_of_date": case.as_of_date,
        "snapshot_id": case.snapshot_id,
        "candidate_targets": case.candidate_targets,
        "measure_type": case.measure_type,
        "risk_fixture_index": case.risk,
        "controls_fixture_index": case.controls,
        "unit": RiskUnit.GBP_MILLIONS,
    }
    if case.supersedes is not None and "supersedes_run_id" not in overrides:
        request["supersedes_run_id"] = _run(case.supersedes).run_id
    return start_daily_run_v2(**{**request, **overrides})


@cache
def _original_json(key: str) -> str:
    """Only cache immutable JSON. Every mutation below starts with a fresh copy."""
    return _run(key).model_dump_json()


def _saved(key: str = "jump") -> Saved:
    saved: Saved = json.loads(_original_json(key))
    return saved


def _refresh_id(saved: Saved, *, manifest: ReplayManifest | None = None) -> None:
    """Isolate a rejection from the run ID check after changing the request or pins."""
    saved["run_id"] = replay_v2.derive_run_id(
        date.fromisoformat(saved["as_of_date"]),
        saved["snapshot_id"],
        tuple(NodeRef.model_validate(node) for node in saved["candidate_targets"]),
        MeasureType(saved["measure_type"]),
        RiskUnit(saved["unit"]),
        saved["supersedes_run_id"],
        manifest if manifest is not None else ReplayManifest.model_validate(saved["manifest"]),
    )


def _with_id(run: DailyRunResultV2, **changes: Any) -> Saved:
    """Keep the ID valid even when a copied pin or candidate violates its own contract."""
    fields = {**vars(run), **changes}
    fields["run_id"] = replay_v2.derive_run_id(
        run.as_of_date, fields["snapshot_id"], fields["candidate_targets"], run.measure_type, run.unit, run.supersedes_run_id, fields["manifest"]
    )
    return fields


def _reject(saved: Saved, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        DailyRunResultV2.model_validate_json(json.dumps(saved))
    with pytest.raises(ValueError, match=message):
        DailyRunResultV2.model_validate(saved)


def _profile(saved: Saved, copy: str) -> Saved:
    result: Saved = saved["targets"][0][copy]
    if copy != "profile":
        result = result["risk_change_profile"]
    return result


def _risk_values(prior: float | None, current: float) -> FixtureIndex:
    risk = build_case().risk.pack.model_dump(mode="json")
    previous, anchor = risk["snapshots"][-2:]
    if prior is None:
        previous["rows"] = []
    else:
        previous["rows"][0]["value"] = prior
    anchor["rows"][0]["value"] = current
    return RiskSummaryFixturePack.model_validate(risk).build_index()


def test_public_exports() -> None:
    v1 = {
        "start_daily_run",
        "DailyRunResult",
        "TargetInvestigationResult",
        "TargetHandoffEntry",
        "HandoffStatus",
        "TerminalRunStatus",
        "ReadinessState",
        "OutcomeKind",
    }
    v2_names = {
        "start_daily_run_v2",
        "DailyRunResultV2",
        "TargetResultV2",
        "ReplayManifest",
        "PackPin",
        "RiskUnit",
        "RiskQuality",
        "TargetOutcome",
        "DriverStatus",
        "NextAction",
    }
    assert sorted(daily.__all__) == sorted(v1 | v2_names)
    assert all(hasattr(daily, name) for name in daily.__all__)
    assert not any("attribution" in name.lower() for name in vars(daily))
    assert not hasattr(daily, "validated_daily_json")
    assert not hasattr(DailyRunResultV2, "validated_daily_json")


@pytest.mark.parametrize("key", CASE_LABELS)
def test_synthetic_cases_reload_equal_without_retrieval(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    result = _run(key)
    payload = result.model_dump_json()
    assert payload == _original_json(key)

    def forbidden(*args: Any, **kwargs: Any) -> None:
        pytest.fail("saved-result validation attempted I/O, retrieval or a walker entry point")

    with monkeypatch.context() as guard:
        for name in (
            "load_risk_summary_fixture_pack",
            "load_controls_integrity_fixture_pack",
            "get_risk_summary",
            "get_profile_dates",
            "get_risk_history",
            "get_risk_change_profile",
            "assess_integrity",
            "summarize_change",
            "assess_time_series",
            "emit_operation",
        ):
            guard.setattr(v2, name, forbidden)
        guard.setattr("src.modules.risk_analytics.service._resolve_fixture_index", forbidden)
        guard.setattr("src.modules.controls_integrity.service._resolve_controls_fixture_index", forbidden)
        guard.setattr(RiskSummaryFixturePack, "build_index", forbidden)
        guard.setattr(ControlsIntegrityFixturePack, "build_index", forbidden)
        guard.setattr("builtins.open", forbidden)
        guard.setattr(Path, "open", forbidden)
        reloaded = DailyRunResultV2.model_validate_json(payload)
    assert reloaded == result
    assert reloaded.model_dump_json() == payload


def test_replay_in_a_new_process_is_byte_identical() -> None:
    expected = b"".join(_original_json(key).encode("utf-8") + b"\n" for key in CASE_LABELS)
    script = """
import sys
from scripts.daily_var_fixtures import CASE_LABELS, build_case
from src.orchestrators.daily_risk_investigation import RiskUnit, start_daily_run_v2

ids = {}
for key in CASE_LABELS:
    case = build_case(key)
    run = start_daily_run_v2(
        case.as_of_date, case.snapshot_id, case.candidate_targets, case.measure_type,
        risk_fixture_index=case.risk, controls_fixture_index=case.controls, unit=RiskUnit.GBP_MILLIONS,
        supersedes_run_id=ids[case.supersedes] if case.supersedes else None,
    )
    ids[key] = run.run_id
    sys.stdout.buffer.write(run.model_dump_json().encode("utf-8") + b"\\n")
"""
    for seed in ("17", "912"):
        replay = subprocess.run(
            [sys.executable, "-B", "-c", script],
            cwd=Path(__file__).resolve().parents[4],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            check=True,
            timeout=60,
        )
        assert replay.stdout == expected


def test_reused_snapshot_id_gives_a_new_run_id(monkeypatch: pytest.MonkeyPatch) -> None:
    case = build_case("failed")
    original = _run("failed")
    assert original.targets[0].quant_interpretation is None and original.targets[0].time_series_assessment is None
    ids = {original.run_id}

    def check(**changes: Any) -> None:
        changed = _run("failed", **changes)
        assert changed.snapshot_id == original.snapshot_id
        assert changed.run_id not in ids
        ids.add(changed.run_id)

    for day in (0, -2, -1):
        risk = case.risk.pack.model_dump()
        risk["snapshots"][day]["rows"][0]["value"] += 1
        check(risk_fixture_index=RiskSummaryFixturePack.model_validate(risk).build_index())
    controls = case.controls.pack.model_dump()
    controls["snapshots"][-1]["rows"][3]["evidence_refs"][0]["evidence_id"] = "amended"
    check(controls_fixture_index=ControlsIntegrityFixturePack.model_validate(controls).build_index())
    for name, index in (("risk_fixture_index", case.risk), ("controls_fixture_index", case.controls)):
        for update in ({"calendar": (date(2026, 1, 2), *CALENDAR)}, {"data_version": "amended"}, {"service_version": "amended"}):
            check(**{name: index.pack.model_copy(update=update).build_index()})
    for version in ("QUANT_WALKER_VERSION", "TIME_SERIES_VERSION"):
        with monkeypatch.context() as patch:
            patch.setattr(replay_v2, version, "older")
            check()


def test_correction_does_not_change_the_earlier_result() -> None:
    earlier = _run("degraded-prior")
    saved = earlier.model_dump_json()
    corrected = _run("corrected", supersedes_run_id=earlier.run_id)
    assert earlier.snapshot_id == corrected.snapshot_id and corrected.supersedes_run_id == earlier.run_id
    assert corrected.run_id != _run("corrected", supersedes_run_id=None).run_id
    assert earlier.targets[0].profile is not None and earlier.targets[0].profile.previous_value == 96.8
    assert corrected.targets[0].profile is not None and corrected.targets[0].profile.previous_value == 100
    assert earlier.model_dump_json() == saved
    assert DailyRunResultV2.model_validate_json(saved) == earlier


@pytest.mark.parametrize("version", WALKERS)
@pytest.mark.parametrize("case", ("failed", "degraded-prior", "control-error", "excluded", "blocked", "walker-error", "both-errors"))
def test_saved_older_walker_version_without_a_result(version: str, case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    field, entry, _ = WALKERS[version]
    if case == "control-error":
        monkeypatch.setattr(
            v2, "assess_integrity", lambda *a, **kw: ServiceError(operation="assess_integrity", status_code="MISSING_CONTROL_CONTEXT")
        )
        run = _run()
    elif case == "excluded":
        run = _run(candidate_targets=(MISSING_BOOK,))
    elif case in ("walker-error", "both-errors"):
        for _, name, _ in WALKERS.values():
            if name == entry or case == "both-errors":
                monkeypatch.setattr(v2, name, lambda *a, **kw: ERROR)
        run = _run()
    else:
        run = _run(case)
    assert all(getattr(t, field) is None for t in run.targets)
    saved = json.loads(run.model_dump_json())
    saved["manifest"][version] = "v0.1.0"
    _refresh_id(saved)
    assert saved["run_id"] != run.run_id
    expected = run.model_copy(update={"manifest": run.manifest.model_copy(update={version: "v0.1.0"}), "run_id": saved["run_id"]})
    assert DailyRunResultV2.model_validate_json(json.dumps(saved)) == expected
    assert DailyRunResultV2.model_validate(saved) == expected
    assert DailyRunResultV2(**vars(expected)) == expected


@pytest.mark.parametrize("copy", COPIES)
@pytest.mark.parametrize("field", ("delta_abs", "delta_pct"))
@pytest.mark.parametrize("omit", (False, True))
def test_saved_deltas_must_be_recorded(copy: str, field: str, omit: bool) -> None:
    saved = _saved()
    profile = _profile(saved, copy)
    if omit:
        del profile[field]
    else:
        profile[field] = None
    _reject(saved, f"{field} must be recorded")


@pytest.mark.parametrize("prior", (None, 0.0))
def test_saved_delta_nulls_follow_the_prior(prior: float | None) -> None:
    result = _run(risk_fixture_index=_risk_values(prior, 120.0))
    payload = result.model_dump_json()
    assert DailyRunResultV2.model_validate_json(payload) == result
    for copy in COPIES if prior is not None else ("profile",):
        profile = _profile(json.loads(payload), copy)
        assert profile["delta_abs"] == (None if prior is None else 120.0)
        assert profile["delta_pct"] is None
        for field in ("delta_abs", "delta_pct"):
            for omit in (False, True):
                saved = json.loads(payload)
                changed = _profile(saved, copy)
                if omit:
                    del changed[field]
                else:
                    changed[field] = 0 if profile[field] is None else None
                _reject(saved, f"{field} must be recorded")


@pytest.mark.parametrize("copy", COPIES)
@pytest.mark.parametrize("field", ("delta_abs", "delta_pct"))
@pytest.mark.parametrize("value", ("1.0", True, False))
def test_saved_deltas_must_be_numbers(copy: str, field: str, value: str | bool) -> None:
    # 1 -> 2 makes both deltas exactly 1. The flat case makes both 0.
    saved = _saved("flat") if value is False else json.loads(_run(risk_fixture_index=_risk_values(1, 2)).model_dump_json())
    profile = _profile(saved, copy)
    assert profile[field] == float(value)
    profile[field] = value
    _reject(saved, f"{field} must be a recorded number")


@pytest.mark.parametrize("copy", COPIES)
@pytest.mark.parametrize("value", (True, False, "60", 60.0, None, "missing"))
def test_saved_history_count_must_be_an_integer(copy: str, value: object) -> None:
    saved = _saved()
    profile = _profile(saved, copy)
    if value == "missing":
        del profile["history_points_used"]
    else:
        profile["history_points_used"] = value
    _reject(saved, "history_points_used must be a recorded integer")


@pytest.mark.parametrize("copy", COPIES)
@pytest.mark.parametrize(("field", "value"), (("delta_abs", False), ("delta_pct", False), ("history_points_used", 60.0)))
def test_typed_profile_copies_do_not_hide_invalid_numbers(copy: str, field: str, value: object) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("flat"))
    target = run.targets[0]
    source = getattr(target, copy)
    profile = source if copy == "profile" else source.risk_change_profile
    changed = profile.model_copy(update={field: value})
    # The altered record still compares equal, but cannot be used to build a run.
    assert changed == profile
    replacement = changed if copy == "profile" else source.model_copy(update={"risk_change_profile": changed})
    altered = target.model_copy(update={copy: replacement})
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2.model_validate({**vars(run), "targets": (altered,)})


@pytest.mark.parametrize("field", ("run_id", "supersedes_run_id"))
@pytest.mark.parametrize("kind", (bytes, bytearray))
def test_run_id_field_is_strict(field: str, kind: type[bytes] | type[bytearray]) -> None:
    saved = _saved("corrected")
    saved[field] = kind(saved[field].encode())
    with pytest.raises(ValueError, match=rf"{field}\s+Input should be a valid string"):
        DailyRunResultV2.model_validate(saved)


def test_candidate_targets_minimum() -> None:
    saved = _saved()
    assert len(DailyRunResultV2.model_validate_json(json.dumps(saved)).candidate_targets) == 1
    saved["candidate_targets"] = ()
    _refresh_id(saved)
    _reject(saved, "candidate_targets.*\\s+Tuple should have at least 1 item")


def test_profile_dates_maximum() -> None:
    saved = _saved()
    assert len(DailyRunResultV2.model_validate_json(json.dumps(saved)).profile_dates) == 60
    saved["profile_dates"].insert(0, "2026-01-02")
    _reject(saved, "profile_dates.*\\s+Tuple should have at most 60 items")


@pytest.mark.parametrize("blank", ("", " \t ", "\x1c", "\x1d", "\x1e", "\x1f"))
def test_saved_snapshot_id_is_not_blank(blank: str) -> None:
    saved = _saved("blocked")
    saved["snapshot_id"] = blank
    _refresh_id(saved)
    _reject(saved, "snapshot_id")
    run = DailyRunResultV2.model_validate_json(_original_json("blocked"))
    with pytest.raises(ValueError, match="snapshot_id"):
        DailyRunResultV2(**_with_id(run, snapshot_id=blank))


@pytest.mark.parametrize("field", ("run_id", "unit", "manifest"))
def test_rule_1_run_id(field: str) -> None:
    saved = _saved()
    if field == "manifest":
        saved["manifest"]["risk"]["sha256"] = "0" * 64
    elif field == "unit":
        saved["unit"] = "FIXTURE_UNITS"
    else:
        saved["run_id"] = RUN_ID
    _reject(saved, "run ID disagrees")


@pytest.mark.parametrize("fault", ("empty", "blocked", "unordered", "duplicate", "wrong-end"))
def test_rule_2_profile_dates(fault: str) -> None:
    saved = _saved("blocked" if fault == "blocked" else "jump")
    dates = saved["profile_dates"]
    if fault == "empty":
        dates.clear()
    elif fault == "blocked":
        dates.append(saved["as_of_date"])
    elif fault == "unordered":
        dates[1], dates[2] = dates[2], dates[1]
    elif fault == "duplicate":
        dates[1] = dates[0]
    else:
        dates.pop()
    _reject(saved, "profile dates")


@pytest.mark.parametrize("fault", ("missing", "extra", "reordered", "display-name"))
def test_rule_3_targets(fault: str) -> None:
    saved = _saved("missing-book")
    targets = saved["targets"]
    if fault == "missing":
        targets.clear()
    elif fault == "extra":
        targets.append(targets[0])
    elif fault == "reordered":
        targets.reverse()
    else:
        saved["candidate_targets"][0]["node_name"] = "Alias"
        _refresh_id(saved)
    _reject(saved, "every requested target must be represented in order")


@pytest.mark.parametrize("source", ("profile", "assessment"))
@pytest.mark.parametrize("field", ("scope", "measure", "date", "snapshot"))
def test_rule_3_evidence_scope(source: str, field: str) -> None:
    saved = _saved("failed")
    target = saved["targets"][0]
    result = target[source]
    if field == "scope":
        result["node_ref"]["node_id"] = "OTHER"
    elif field == "measure":
        result["measure_type"] = "ES_97_5"
        if source == "profile":
            target["control_handoff"]["measure_type"] = result["measure_type"]
    elif field == "date":
        result.update(as_of_date="2026-03-30", generated_at="2026-03-30T18:00:00Z")
    else:
        result["snapshot_id"] = "OTHER"
    _reject(saved, "target evidence disagrees with the requested scope, measure, date or snapshot")


@pytest.mark.parametrize("pack", ("risk", "controls"))
@pytest.mark.parametrize("field", ("data_version", "service_version"))
def test_rule_3_pack_versions(pack: str, field: str) -> None:
    saved = _saved()
    saved["manifest"][pack][field] = "other"
    _refresh_id(saved)
    _reject(saved, "pack versions disagree with the manifest")


@pytest.mark.parametrize("version", WALKERS)
@pytest.mark.parametrize("other_fails", (False, True))
def test_rule_3_walker_versions(version: str, other_fails: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    field, _, label = WALKERS[version]
    if other_fails:
        other = next(entry for name, (_, entry, _) in WALKERS.items() if name != version)
        monkeypatch.setattr(v2, other, lambda *a, **kw: ERROR)
    # A result even on a later target binds the walker version for the whole run.
    saved = json.loads(_run(candidate_targets=(MISSING_BOOK, RATES)).model_dump_json())
    assert saved["targets"][1][field] is not None
    saved["manifest"][version] = "v0.1.0"
    _refresh_id(saved)
    _reject(saved, f"{label} version must match the manifest")
    saved["targets"][1][field]["walker_version"] = "v0.1.0"
    _reject(saved, "does not follow from its profile")


def test_rule_4_control_assessment() -> None:
    saved = _saved()
    saved["targets"][0]["assessment"]["trust_state"] = "BLOCKED"
    _reject(saved, "control assessment contradicts its checks")


@pytest.mark.parametrize(
    ("fault", "message"),
    (("current", "current observation"), ("prior", "comparison observation"), ("count", "observation count disagrees with history")),
)
def test_rule_5_profile_history(fault: str, message: str) -> None:
    saved = _saved("failed")
    if fault == "count":
        saved["targets"][0]["profile"]["history_points_used"] -= 1
    else:
        points = saved["targets"][0]["history"]["points"]
        points[-1 if fault == "current" else -2]["value"] += 1
    _reject(saved, message)


@pytest.mark.parametrize("walker", COPIES[1:])
@pytest.mark.parametrize("fault", ("profile", "handoff"))
def test_rule_6_walker_evidence(walker: str, fault: str) -> None:
    saved = _saved()
    target = saved["targets"][0]
    if fault == "profile":
        _profile(saved, walker)["data_version"] = "different"
        _reject(saved, "walker evidence must match the target profile")
        return
    if walker == "quant_interpretation":
        target[walker]["significance"] = "LOW"
        target["next_action"] = "REVIEW_MOVE"
    else:
        target[walker]["current_z_score"] = None
    _reject(saved, "does not follow from its profile")


@pytest.mark.parametrize(
    ("fault", "message"),
    (
        ("wrong-state", "readiness state"),
        ("blocked-reason", "readiness reason codes"),
        ("missing-reason", "readiness reason codes"),
        ("extra-reason", "readiness reason codes"),
        ("canary-missing", "readiness reason codes"),
        ("canary-wrong", "readiness reason codes"),
        ("different-errors", "skip all targets with the same error"),
        ("not-skipped", "skip all targets with the same error"),
        ("skipped", "ready run cannot skip targets"),
    ),
)
def test_rule_7_readiness(fault: str, message: str) -> None:
    saved = _saved("blocked")
    if fault == "wrong-state":
        saved["readiness_state"] = "READY"
    elif fault == "blocked-reason":
        saved["readiness_reason_codes"] = ["UNSUPPORTED_MEASURE"]
    elif fault == "missing-reason":
        saved["readiness_reason_codes"] = []
    elif fault == "extra-reason":
        saved = _saved("missing-book")
        saved["readiness_reason_codes"] = ["READINESS_CANARY_MISSING_NODE"]
    elif fault.startswith("canary"):
        saved = json.loads(_run(candidate_targets=(MISSING_BOOK, RATES)).model_dump_json())
        saved["readiness_reason_codes"] = [] if fault == "canary-missing" else ["MISSING_NODE"]
    elif fault == "skipped":
        saved = _saved("missing-book")
        saved["targets"][1] = _saved("blocked")["targets"][0]
        saved["targets"][1]["node_ref"] = saved["candidate_targets"][1]
    else:
        saved = json.loads(_run("blocked", candidate_targets=(RATES, MISSING_BOOK)).model_dump_json())
        if fault == "different-errors":
            saved["targets"][1]["service_error"]["status_reasons"] = ["different"]
        else:
            saved["targets"][1] = _saved("missing-book")["targets"][1]
    _reject(saved, message)


def test_rule_7_quality() -> None:
    saved = _saved("history-gap")
    target = saved["targets"][0]
    assert target["quality"] == "HISTORY_LIMITED"
    # The walker caveats still require a caveated handoff, even if quality were USABLE.
    target.update(quality="USABLE", next_action="REQUEST_ATTRIBUTION")
    saved["degraded"] = False
    _reject(saved, "risk quality disagrees with the profile and history")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("outcome", "FAILED", "target outcome must reflect"),
        ("control_handoff", "PROCEED_WITH_CAVEAT", "control handoff contradicts"),
        ("quant_interpretation", None, "both analytical outcomes are required"),
        ("time_series_assessment", None, "both analytical outcomes are required"),
        ("handoff_status", "PROCEED_WITH_CAVEAT", "final handoff contradicts"),
        ("driver_status", "NOT_ASSESSED", "driver status contradicts"),
        ("next_action", "REVIEW_MOVE", "next action contradicts"),
    ),
)
def test_rule_7_target_fields(field: str, value: str | None, message: str) -> None:
    saved = _saved()
    target = saved["targets"][0]
    if field == "control_handoff":
        target[field]["handoff_status"] = value
    else:
        target[field] = value
    _reject(saved, message)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("assessed_count", 0),
        ("partial", False),
        ("degraded", True),
        ("terminal_status", "COMPLETED"),
        ("generated_at", "2026-03-27T18:01:00Z"),
    ),
)
def test_rule_7_completion(field: str, value: object) -> None:
    saved = _saved("missing-book")
    assert saved[field] != value
    saved[field] = value
    _reject(saved, field)


@pytest.mark.parametrize("fault", ("walker-error", "excluded", "altered-history"))
def test_repeated_targets_must_agree(fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    alias = RATES.model_copy(update={"node_name": "Alternate label"})
    repeated = _run(candidate_targets=(RATES, alias))
    assert tuple(t.node_ref for t in repeated.targets) == (RATES, alias)
    assert DailyRunResultV2.model_validate_json(repeated.model_dump_json()) == repeated
    saved = json.loads(repeated.model_dump_json())
    if fault == "walker-error":
        monkeypatch.setattr(v2, "summarize_change", lambda *a, **kw: ERROR)
        saved["targets"][1] = json.loads(_run(candidate_targets=(alias,)).model_dump_json())["targets"][0]
        saved.update(assessed_count=1, partial=True, terminal_status="COMPLETED_WITH_FAILURES")
    elif fault == "excluded":
        saved["targets"][1] = _saved("missing-book")["targets"][1]
        saved["targets"][1]["node_ref"] = saved["candidate_targets"][1]
        saved.update(assessed_count=1, partial=True, terminal_status="COMPLETED_WITH_CAVEATS")
    else:
        saved["targets"][1]["history"]["points"][0]["value"] += 0.01
    _reject(saved, "repeated scope must have the same evidence")


@pytest.mark.parametrize("change", ("result", "manifest", "both"))
def test_saved_orchestrator_version_is_fixed(change: str) -> None:
    saved = _saved("blocked")
    if change in ("result", "both"):
        saved["orchestrator_version"] = "9.9.9"
    if change in ("manifest", "both"):
        saved["manifest"]["orchestrator_version"] = "9.9.9"
    _refresh_id(saved)
    _reject(saved, "current orchestrator version")


@pytest.mark.parametrize(
    "invalid", ("", "  ", "degraded-prior", RUN_ID + "\n", "\n" + RUN_ID, RUN_ID + "0", RUN_ID[:-1], RUN_ID.replace("abc", "ABC"))
)
def test_saved_correction_link(invalid: str) -> None:
    saved = _saved("corrected")
    saved["supersedes_run_id"] = invalid
    _refresh_id(saved)
    _reject(saved, "supersedes_run_id")


def test_rounded_percentage_in_every_copy_is_rejected() -> None:
    risk = build_case("unstable").risk.pack.model_dump()
    risk["snapshots"][-1]["rows"][0]["value"] = 104.999999998
    result = _run("unstable", risk_fixture_index=RiskSummaryFixturePack.model_validate(risk).build_index())
    saved = json.loads(result.model_dump_json())
    target = saved["targets"][0]
    assert target["profile"]["delta_pct"] < 0.05 and target["next_action"] == "REVIEW_MOVE"
    for copy in COPIES:
        _profile(saved, copy)["delta_pct"] = 0.05
    target["quant_interpretation"].update(change_kind="COMBINED", significance="MODERATE")
    target["next_action"] = "REQUEST_ATTRIBUTION"
    _reject(saved, "recorded deltas must match the exact change")


def test_calendar_missing_a_listed_gap_is_rejected() -> None:
    saved = _saved("history-gap")
    saved["profile_dates"].remove("2026-02-18")
    _reject(saved, "history status or dated reasons disagree")


def test_clean_history_with_a_false_reason_is_rejected() -> None:
    saved = _saved()
    saved["targets"][0]["history"]["status_reasons"] = ["DEGRADED_DATES:2026-02-18"]
    _reject(saved, "history status or dated reasons disagree")


@pytest.mark.parametrize("book_first", (False, True))
@pytest.mark.parametrize("fault", ("foreign-id", "absent-snapshot", "degraded-snapshot"))
def test_conflicting_snapshot_ids_between_targets_are_rejected(book_first: bool, fault: str) -> None:
    risk = build_case().risk.pack.model_dump(mode="json")
    for day in risk["snapshots"]:
        if fault == "foreign-id" or day["as_of_date"] != CALENDAR[-2].isoformat():
            day["rows"].append({**day["rows"][0], "node_ref": MISSING_BOOK.model_dump(mode="json"), "value": 7.5})
    nodes = (MISSING_BOOK, RATES) if book_first else (RATES, MISSING_BOOK)
    run = _run(candidate_targets=nodes, risk_fixture_index=RiskSummaryFixturePack.model_validate(risk).build_index())
    assert DailyRunResultV2.model_validate_json(run.model_dump_json()) == run
    saved = json.loads(run.model_dump_json())
    book = saved["targets"][nodes.index(MISSING_BOOK)]
    if fault == "foreign-id":
        book["history"]["points"][0]["snapshot_id"] = "OTHER-PACK"
        message = "risk snapshot ID and date must agree across all targets"
    elif fault == "absent-snapshot":
        book["profile"]["status_reasons"][0] = "COMPARE_SNAPSHOT_NOT_FOUND:2026-03-26"
        message = "missing comparison snapshot cannot be present for another target"
    else:
        book["profile"]["status_reasons"].insert(0, "COMPARE_POINT_DEGRADED:2026-03-26")
        message = "comparison snapshot quality must agree across all targets"
    _reject(saved, message)


@pytest.mark.parametrize("version", WALKERS)
def test_saved_absent_walker_still_needs_a_nonblank_version(version: str) -> None:
    saved = _saved("blocked")
    manifest = ReplayManifest.model_validate(saved["manifest"]).model_copy(update={version: " \t "})
    saved["manifest"] = manifest.model_dump(mode="json")
    _refresh_id(saved, manifest=manifest)
    _reject(saved, f"manifest.{version}")


@pytest.mark.parametrize(
    ("pack", "field", "value"),
    [
        *((None, name, " \t ") for name in WALKERS),
        *((pack, name, " \t ") for pack in ("risk", "controls") for name in ("data_version", "service_version")),
        *((pack, "sha256", "bad") for pack in ("risk", "controls")),
    ],
)
def test_typed_manifest_rechecks_every_pin(pack: str | None, field: str, value: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("blocked"))
    change = {field: value} if pack is None else {pack: getattr(run.manifest, pack).model_copy(update={field: value})}
    manifest = run.manifest.model_copy(update=change)
    fields = _with_id(run, manifest=manifest)
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2(**fields)
    saved = _saved("blocked")
    saved.update(manifest=manifest.model_dump(mode="json"), run_id=fields["run_id"])
    _reject(saved, field)


@pytest.mark.parametrize("node_id", (" \t ", " PADDED "))
def test_typed_candidate_must_validate_unchanged(node_id: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("blocked"))
    node = run.candidate_targets[0].model_copy(update={"node_id": node_id})
    target = run.targets[0].model_copy(update={"node_ref": node})
    fields = _with_id(run, candidate_targets=(node,), targets=(target,))
    with pytest.raises(ValueError, match="node_id|NodeRef"):
        DailyRunResultV2(**fields)


@pytest.mark.parametrize("name", ("profile", "assessment"))
@pytest.mark.parametrize(("field", "value"), (("legal_entity_id", "WRONG"), ("node_level", NodeLevel.BOOK)))
def test_typed_evidence_must_match_its_scope_mirrors(name: str, field: str, value: object) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    altered = getattr(target, name).model_copy(update={field: value})
    with pytest.raises(ValueError, match=f"{field} must mirror node_ref"):
        DailyRunResultV2(**{**vars(run), "targets": (target.model_copy(update={name: altered}),)})
    with pytest.raises(ValueError, match=f"{field} must mirror node_ref"):
        daily.TargetResultV2(**{**vars(target), name: altered})
    saved = _saved("failed")
    saved["targets"][0][name][field] = value
    _reject(saved, f"{field} must mirror node_ref")


@pytest.mark.parametrize("field", ("trust_state", "assessment_status"))
def test_typed_assessment_rejects_text_before_the_control_gate(field: str, monkeypatch: pytest.MonkeyPatch) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("jump"))
    target = run.targets[0]
    assert target.assessment is not None
    text = getattr(target.assessment, field).value
    altered = target.assessment.model_copy(update={field: text})

    def forbidden(*args: Any, **kwargs: Any) -> None:
        pytest.fail("malformed typed evidence reached the control gate")

    monkeypatch.setattr(daily.contracts_v2, "validate_assessment", forbidden)
    monkeypatch.setattr(daily.contracts_v2, "_build_handoff_entry", forbidden)
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2(**{**vars(run), "targets": (target.model_copy(update={"assessment": altered}),)})
    with pytest.raises(ValueError, match=field):
        daily.TargetResultV2(**{**vars(target), "assessment": altered})


@pytest.mark.parametrize(("name", "field"), (("assessment", "check_results"), ("history", "points")))
def test_typed_evidence_rejects_iterators_without_reading_them(name: str, field: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("jump"))
    target = run.targets[0]
    source = getattr(target, name)
    values = getattr(source, field)
    iterator = iter(values)
    altered = source.model_copy(update={field: iterator})
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2(**{**vars(run), "targets": (target.model_copy(update={name: altered}),)})
    with pytest.raises(ValueError, match=field):
        daily.TargetResultV2(**{**vars(target), name: altered})
    assert tuple(iterator) == values


@pytest.mark.parametrize("field", ("candidate_targets", "targets"))
def test_typed_sequences_reject_iterators_without_reading_them(field: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("blocked"))
    values = getattr(run, field)
    iterator = iter(values)
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2(**{**vars(run), field: iterator})
    assert tuple(iterator) == values


def test_typed_evidence_survives_validation_unchanged() -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("jump"))
    checked = DailyRunResultV2(**vars(run))
    assert checked.manifest is run.manifest
    assert checked.candidate_targets[0] is run.candidate_targets[0]
    assert checked.targets[0] is run.targets[0]
    assert checked.model_dump_json() == run.model_dump_json()


def test_snapshot_id_preserves_nonblank_text() -> None:
    snapshot = " \x1c NEW-ID \x1f "
    run = _run("blocked", snapshot_id=snapshot)
    assert run.snapshot_id == snapshot
    assert DailyRunResultV2.model_validate_json(run.model_dump_json()) == run


@pytest.mark.parametrize("container", (deque, set, frozenset))
@pytest.mark.parametrize("field", ("candidate_targets", "targets", "profile_dates", "readiness_reason_codes"))
def test_ordered_sequences_require_lists_or_tuples(field: str, container: Any) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("blocked"))
    with pytest.raises(ValueError, match=field):
        DailyRunResultV2(**{**vars(run), field: container(getattr(run, field))})


@pytest.mark.parametrize("change", ({"legal_entity_id": "WRONG"}, {"trust_state": "BLOCKED"}))
def test_deque_cannot_bypass_typed_evidence_validation(change: Saved) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    assert target.assessment is not None
    altered = target.model_copy(update={"assessment": target.assessment.model_copy(update=change)})
    with pytest.raises(ValueError, match="targets"):
        DailyRunResultV2(**{**vars(run), "targets": deque([altered])})


def _reject_mixed_target(run: DailyRunResultV2, target: Saved, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        daily.TargetResultV2(**target)
    with pytest.raises(ValueError, match=message):
        DailyRunResultV2(**{**vars(run), "targets": [target]})


@pytest.mark.parametrize("field", ("evidence_id", "evidence_type"))
@pytest.mark.parametrize("typed_check", (False, True))
def test_copied_evidence_under_mixed_mappings(field: str, typed_check: bool) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    assessment = target.assessment
    assert assessment is not None
    checks = list(assessment.check_results)
    check = checks[3]
    bad = check.evidence_refs[0].model_copy(update={field: ""})
    mixed = check.model_copy(update={"evidence_refs": (bad,)}) if typed_check else {**vars(check), "evidence_refs": [bad]}
    payload = {**vars(assessment), "check_results": (*checks[:3], mixed, *checks[4:])}
    _reject_mixed_target(run, {**vars(target), "assessment": payload}, field)


@pytest.mark.parametrize("field", ("check_state", "check_type", "reason_codes"))
def test_typed_check_with_text_in_an_assessment_mapping(field: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    assert target.assessment is not None
    checks = list(target.assessment.check_results)
    check = checks[3]
    text = tuple(code.value for code in check.reason_codes) if field == "reason_codes" else getattr(check, field).value
    checks[3] = check.model_copy(update={field: text})
    payload = {**vars(target.assessment), "check_results": checks}
    _reject_mixed_target(run, {**vars(target), "assessment": payload}, field)


def test_typed_point_with_text_date_in_a_history_mapping() -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    assert target.history is not None
    first, *rest = target.history.points
    point = first.model_copy(update={"date": first.date.isoformat()})
    history = {**vars(target.history), "points": [point, *rest]}
    _reject_mixed_target(run, {**vars(target), "history": history}, "date")


@pytest.mark.parametrize("container", (deque, set, frozenset, iter))
def test_mixed_history_rejects_other_containers_without_consumption(container: Any) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("jump"))
    target = run.targets[0]
    assert target.history is not None
    points = container(target.history.points)
    _reject_mixed_target(run, {**vars(target), "history": {**vars(target.history), "points": points}}, "points")
    if container is iter:
        assert tuple(points) == target.history.points


@pytest.mark.parametrize("mapping", (UserDict, MappingProxyType))
@pytest.mark.parametrize("field", (*COPIES, "assessment"))
def test_mapping_inputs_use_the_same_scope_validation_as_dicts(mapping: Any, field: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("jump" if field in COPIES[1:] else "failed"))
    target = run.targets[0]
    original = getattr(target, field)

    def payload(**change: object) -> Saved:
        if field in COPIES[1:]:
            profile = mapping({**vars(original.risk_change_profile), **change})
            return {**vars(target), field: {**vars(original), "risk_change_profile": profile}}
        return {**vars(target), field: mapping({**vars(original), **change})}

    assert DailyRunResultV2(**{**vars(run), "targets": [payload()]}) == run
    _reject_mixed_target(run, payload(legal_entity_id="WRONG"), "legal_entity_id must mirror node_ref")


@pytest.mark.parametrize("key", ("failed", "jump"))
def test_valid_mixed_payloads_preserve_evidence_and_replay(key: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json(key))
    target = run.targets[0]
    assert target.assessment is not None and target.history is not None
    checks = target.assessment.check_results
    assessment = {**vars(target.assessment), "check_results": [*checks[:3], vars(checks[3]), *checks[4:]]}
    point, *rest = target.history.points
    history = {**vars(target.history), "points": (vars(point), *rest)}
    mixed = {**vars(target), "assessment": assessment, "history": history}
    fields = {**vars(run), "candidate_targets": list(run.candidate_targets), "manifest": vars(run.manifest), "targets": [mixed]}
    checked = DailyRunResultV2(**fields)
    assert checked == run
    assert checked.targets[0].history is not None and checked.targets[0].history.points[1] is rest[0]
    assert checked.model_dump_json() == run.model_dump_json()
    assert DailyRunResultV2.model_validate(checked) is checked
    assert daily.TargetResultV2.model_validate(target) is target


def test_recursive_input_is_rejected_without_following_a_cycle() -> None:
    saved = _saved("failed")
    saved["targets"][0]["assessment"]["check_results"][3]["evidence_refs"] = [saved]
    with pytest.raises(ValueError):
        DailyRunResultV2.model_validate(saved)


@pytest.mark.parametrize("fault", ("manifest", "scope", "outcome", "driver", "control-status", "iterator"))
def test_existing_model_instances_are_rechecked(fault: str) -> None:
    run = DailyRunResultV2.model_validate_json(_original_json("failed"))
    target = run.targets[0]
    assert target.assessment is not None
    if fault == "manifest":
        manifest = run.manifest.model_copy(update={"quant_version": " "})
        altered = run.model_copy(update=_with_id(run, manifest=manifest))
        message = "quant_version"
    elif fault == "iterator":
        iterator = iter(run.targets)
        altered = run.model_copy(update={"targets": iterator})
        message = "targets"
    else:
        change: dict[str, object]
        if fault == "scope":
            change = {"assessment": target.assessment.model_copy(update={"legal_entity_id": "WRONG"})}
            message = "legal_entity_id"
        elif fault == "control-status":
            change = {"assessment": target.assessment.model_copy(update={"trust_state": "BLOCKED"})}
            message = "trust_state"
        elif fault == "outcome":
            change = {"outcome": daily.TargetOutcome.FAILED}
            message = "outcome"
        else:
            change = {"driver_status": daily.DriverStatus.UNCONFIRMED}
            message = "driver status"
        bad_target = target.model_copy(update=change)
        altered = run.model_copy(update={"targets": (bad_target,)})
        with pytest.raises(ValueError, match=message):
            daily.TargetResultV2.model_validate(bad_target)
    with pytest.raises(ValueError, match=message):
        DailyRunResultV2.model_validate(altered)
    if fault == "iterator":
        assert tuple(iterator) == run.targets
