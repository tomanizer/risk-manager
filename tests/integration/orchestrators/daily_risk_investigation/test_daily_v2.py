"""The live v2 daily run over the real pinned services (PRD-5.1-v2, WI-5.1.7)."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest

from scripts.daily_var_fixtures import CALENDAR, CASE_LABELS, MEASURE, MISSING_BOOK, RATES, build_case
from src.modules.controls_integrity import (
    ControlsIntegrityFixtureIndex,
    ControlsIntegrityFixturePack,
    IntegrityAssessment,
    TrustState,
    validate_assessment,
)
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, SummaryStatus, VolatilityChangeFlag, VolatilityRegime
from src.modules.risk_analytics.fixtures import FixtureIndex, RiskSummaryFixturePack
from src.orchestrators.daily_risk_investigation import v2
from src.orchestrators.daily_risk_investigation.contracts_v2 import DailyRunResultV2
from src.orchestrators.daily_risk_investigation.replay_v2 import RiskUnit
from src.shared import ServiceError
from src.walkers.data_controller import assess_integrity
from src.walkers.quant import walker as quant_walker
from src.walkers.time_series import walker as series_walker

DAY = CALENDAR[-1]
PIN = f"DEMO-{DAY}"
BOOK = MISSING_BOOK
ERROR = ServiceError(operation="get_risk_change_profile", status_code="MISSING_SNAPSHOT", status_reasons=("test",))
WALKERS = ("summarize_change", "assess_time_series")


def _run(key: str = "jump", **changes: Any) -> DailyRunResultV2:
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
    return v2.start_daily_run_v2(**{**request, **changes})


def _spy(monkeypatch: pytest.MonkeyPatch, name: str, **config: Any) -> MagicMock:
    """Replace a name used by the run with a recorder that still calls the original by default."""
    spy = MagicMock(**(config or {"side_effect": getattr(v2, name)}))
    monkeypatch.setattr(v2, name, spy)
    return spy


def _assert_rejected(monkeypatch: pytest.MonkeyPatch, match: str | None, key: str = "jump", **changes: Any) -> None:
    """The run raises ValueError with no analytical walker call and no event."""
    spies = [_spy(monkeypatch, name) for name in (*WALKERS, "emit_operation")]
    with pytest.raises(ValueError, match=match):
        _run(key, **changes)
    for spy in spies:
        spy.assert_not_called()


def _risk(edit: Callable[[list[dict[str, Any]]], object], key: str = "jump") -> FixtureIndex:
    data = build_case(key).risk.pack.model_dump()
    data["snapshots"] = list(data["snapshots"])
    edit(data["snapshots"])
    return RiskSummaryFixturePack.model_validate(data).build_index()


def _controls(edit: Callable[[list[dict[str, Any]]], object], key: str = "jump") -> ControlsIntegrityFixtureIndex:
    data = build_case(key).controls.pack.model_dump()
    data["snapshots"] = list(data["snapshots"])
    edit(data["snapshots"])
    return ControlsIntegrityFixturePack.model_validate(data).build_index()


def _with_copies(key: str = "jump", **changes: Any) -> dict[str, Any]:
    """Packs in which every row also exists with ``changes`` applied, for example for a second target."""

    def copy_rows(snapshots: list[dict[str, Any]]) -> None:
        for snapshot in snapshots:
            snapshot["rows"] = (*snapshot["rows"], *({**row, **changes} for row in snapshot["rows"]))

    return {"risk_fixture_index": _risk(copy_rows, key), "controls_fixture_index": _controls(copy_rows, key)}


def _two_targets(key: str = "jump") -> dict[str, Any]:
    return {**_with_copies(key, node_ref=BOOK), "candidate_targets": (RATES, BOOK)}


def _genuine_assessment(node: NodeRef = RATES, measure: MeasureType = MEASURE, day: date = DAY, **indexes: Any) -> IntegrityAssessment:
    case = build_case()
    pins = {"risk_fixture_index": case.risk, "controls_fixture_index": case.controls, **indexes}
    result = assess_integrity(node, measure, day, f"DEMO-{day}", **pins)
    assert isinstance(result, IntegrityAssessment)
    return result


# Quality, final handoff, driver, action for each target, then terminal status, partial and degraded.
JUMP = ("USABLE", "READY_FOR_HANDOFF", "UNCONFIRMED", "REQUEST_ATTRIBUTION")
SMALL = ("USABLE", "READY_FOR_HANDOFF", "UNCONFIRMED", "REVIEW_MOVE")
HELD = ("USABLE", "HOLD_BLOCKING_TRUST", "NOT_ASSESSED", "RESOLVE_CONTROLS")
PRD_TABLE: dict[str, tuple[Any, ...]] = {
    "jump": ((JUMP,), "COMPLETED", False, False),
    "flat": ((SMALL,), "COMPLETED", False, False),
    "unstable": ((SMALL,), "COMPLETED", False, False),
    "failed": ((HELD,), "COMPLETED_WITH_CAVEATS", False, False),
    "flat-failed": ((HELD,), "COMPLETED_WITH_CAVEATS", False, False),
    "degraded-prior": (
        (("COMPARISON_DEGRADED", "PROCEED_WITH_CAVEAT", "NOT_ASSESSED", "VALIDATE_COMPARISON"),),
        "COMPLETED_WITH_CAVEATS",
        False,
        True,
    ),
    "corrected": ((JUMP,), "COMPLETED", False, False),
    "history-gap": ((("HISTORY_LIMITED", "PROCEED_WITH_CAVEAT", "UNCONFIRMED", "REVIEW_HISTORY"),), "COMPLETED_WITH_CAVEATS", False, True),
    "missing-book": ((JUMP, ("UNAVAILABLE", None, "NOT_ASSESSED", "RESTORE_TARGET")), "COMPLETED_WITH_CAVEATS", True, False),
    "blocked": ((("UNAVAILABLE", None, "NOT_ASSESSED", "RESTORE_READINESS"),), "BLOCKED_READINESS", False, False),
}


@pytest.mark.parametrize("key", CASE_LABELS)
def test_synthetic_cases_match_the_prd_table(key: str) -> None:
    link = _run("degraded-prior").run_id if build_case(key).supersedes else None
    run = _run(key, supersedes_run_id=link)
    rows = tuple((t.quality, t.handoff_status, t.driver_status, t.next_action) for t in run.targets)
    assert (rows, run.terminal_status, run.partial, run.degraded) == PRD_TABLE[key]
    assert run.assessed_count == (0 if key == "blocked" else 1)
    assert run.profile_dates == (() if key == "blocked" else CALENDAR)
    assert run.generated_at == datetime(2026, 3, 27, 18, tzinfo=timezone.utc)
    assert run.supersedes_run_id == link and run.unit == "GBP_MILLIONS" and run.orchestrator_version == "2.0.0"
    assert _run(key, supersedes_run_id=link) == run


def test_stage_order_and_single_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, NodeRef]] = []
    risk_indexes: list[object] = []
    control_indexes: list[object] = []

    def record(name: str) -> None:
        original = getattr(v2, name)

        def call(*args: Any, **kwargs: Any) -> object:
            given = dict(inspect.signature(original).bind(*args, **kwargs).arguments)
            calls.append((name, given.pop("node_ref")))
            controls = given.pop("controls_fixture_index", None)
            if controls is not None:
                control_indexes.append(controls)
            risk_indexes.append(given.pop("risk_fixture_index" if name == "assess_integrity" else "fixture_index"))
            dates = {"start_date": CALENDAR[0], "end_date": DAY} if name == "get_risk_history" else {"as_of_date": DAY}
            # Nothing else is passed, so every other option keeps its default.
            assert given == {"measure_type": MEASURE, "snapshot_id": PIN, **dates}
            return original(*args, **kwargs)

        monkeypatch.setattr(v2, name, call)

    names = ("get_risk_summary", "assess_integrity", "get_risk_history", "get_risk_change_profile", *WALKERS)
    for name in names:
        record(name)
    (target,) = _run().targets
    assert calls == [(name, RATES) for name in names if name != "get_risk_change_profile"]
    assert target.quant_interpretation is not None and target.time_series_assessment is not None
    assert target.profile == target.quant_interpretation.risk_change_profile == target.time_series_assessment.risk_change_profile

    calls.clear()
    risk_indexes.clear()
    control_indexes.clear()
    _run(**_two_targets())
    order = [name for name, _ in calls]
    assert max(i for i, name in enumerate(order) if name == "assess_integrity") < order.index("summarize_change")
    walked = [call for call in calls if call[0] in (*WALKERS, "assess_integrity")]
    assert len(walked) == 6 and all((name, node) in walked for name in (*WALKERS, "assess_integrity") for node in (RATES, BOOK))
    assert len({id(index) for index in risk_indexes}) == len({id(index) for index in control_indexes}) == 1


@pytest.mark.parametrize(
    ("nodes", "outcomes"),
    [
        ((BOOK, RATES), ("EXCLUDED", "ASSESSED")),
        ((RATES, BOOK), ("ASSESSED", "EXCLUDED")),
        ((BOOK, BOOK), ("EXCLUDED", "EXCLUDED")),
        ((RATES, BOOK, RATES), ("ASSESSED", "EXCLUDED", "ASSESSED")),
        ((RATES, RATES), ("ASSESSED", "ASSESSED")),
    ],
)
def test_every_requested_target_is_accounted_for(nodes: tuple[NodeRef, ...], outcomes: tuple[str, ...]) -> None:
    run = _run(candidate_targets=nodes)
    assert run.candidate_targets == tuple(t.node_ref for t in run.targets) == nodes
    assert tuple(t.outcome for t in run.targets) == outcomes
    assert run.assessed_count == outcomes.count("ASSESSED") and run.partial == (len(set(outcomes)) == 2)
    assert run.readiness_state == "READY"
    assert run.readiness_reason_codes == (("READINESS_CANARY_MISSING_NODE",) if nodes[0] == BOOK else ())
    expected = {("EXCLUDED",): "FAILED_ALL_TARGETS", ("ASSESSED",): "COMPLETED"}
    assert run.terminal_status == expected.get(tuple(set(outcomes)), "COMPLETED_WITH_CAVEATS")
    for target in run.targets:
        if target.outcome == "EXCLUDED":
            assert target.service_error is not None and target.service_error.status_code == "MISSING_NODE"


@pytest.mark.parametrize(
    ("change", "reason"), [({"snapshot_id": "absent"}, "MISSING_SNAPSHOT"), ({"measure_type": MeasureType.ES_97_5}, "UNSUPPORTED_MEASURE")]
)
def test_blocked_readiness_skips_every_target(change: dict[str, Any], reason: str, monkeypatch: pytest.MonkeyPatch) -> None:
    summary = _spy(monkeypatch, "get_risk_summary")
    later = [_spy(monkeypatch, name) for name in ("assess_integrity", "get_risk_history", "get_risk_change_profile", *WALKERS)]
    run = _run(candidate_targets=(BOOK, RATES), **change)
    assert summary.call_count == 1
    for spy in later:
        spy.assert_not_called()
    assert (run.readiness_state, run.readiness_reason_codes, run.terminal_status) == ("BLOCKED", (reason,), "BLOCKED_READINESS")
    assert run.profile_dates == () and run.assessed_count == 0 and not run.partial and not run.degraded
    assert [t.node_ref for t in run.targets] == [BOOK, RATES]
    assert run.targets[0].service_error == run.targets[1].service_error
    for target in run.targets:
        assert (target.outcome, target.next_action) == ("SKIPPED", "RESTORE_READINESS")
        assert target.service_error is not None and target.service_error.status_code == reason


@pytest.mark.parametrize(("first", "code"), [(True, "SERVICE_DOWN"), (False, "MISSING_SNAPSHOT"), (False, "UNSUPPORTED_MEASURE")])
def test_unexpected_selection_error_raises(first: bool, code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    original = v2.get_risk_summary
    error = ServiceError(operation="get_risk_summary", status_code=code)
    monkeypatch.setattr(v2, "get_risk_summary", lambda node, *a, **kw: error if (node == RATES) == first else original(node, *a, **kw))
    controller = _spy(monkeypatch, "assess_integrity")
    _assert_rejected(monkeypatch, "unexpected selection error", candidate_targets=(RATES, BOOK))
    controller.assert_not_called()


def test_summary_of_another_target_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    original = v2.get_risk_summary
    monkeypatch.setattr(v2, "get_risk_summary", lambda node, *a, **kw: original(BOOK, *a, **kw))
    _assert_rejected(monkeypatch, "risk summary is not for the requested target", **{**_two_targets(), "candidate_targets": (RATES,)})


@pytest.mark.parametrize(("key", "delta"), [("failed", 0.2), ("flat-failed", 0.0)])
def test_hold_keeps_facts_without_interpretation(key: str, delta: float, monkeypatch: pytest.MonkeyPatch) -> None:
    walkers = [_spy(monkeypatch, name) for name in WALKERS]
    (target,) = _run(key).targets
    for walker in walkers:
        walker.assert_not_called()
    assert target.outcome == "ASSESSED"
    assert target.profile is not None and target.profile.delta_pct == delta
    assert target.history is not None and len(target.history.points) == 60
    assert target.control_handoff is not None and target.control_handoff.blocking_reason_codes == ("RECONCILIATION_FAIL",)
    assert target.assessment is not None
    assert target.assessment.check_results[3].evidence_refs[0].evidence_id == "BRK-2026-03-27-DESK_RATES_MACRO"
    assert target.quant_interpretation is target.time_series_assessment is None
    assert target.quant_service_error is target.time_series_service_error is None


@pytest.mark.parametrize(
    ("position", "change", "quality", "action"),
    [
        pytest.param(-1, "row", "CURRENT_DEGRADED", "VALIDATE_CURRENT", id="current-row"),
        pytest.param(-1, "snapshot", "CURRENT_DEGRADED", "VALIDATE_CURRENT", id="current-snapshot"),
        pytest.param(-2, "row", "COMPARISON_DEGRADED", "VALIDATE_COMPARISON", id="degraded-prior"),
        pytest.param(-2, "missing", "COMPARISON_MISSING", "VALIDATE_COMPARISON", id="missing-prior"),
    ],
)
def test_unusable_comparison_calls_neither_walker(position: int, change: str, quality: str, action: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(snapshots: list[dict[str, Any]]) -> None:
        if change == "row":
            snapshots[position]["rows"][0]["status"] = "DEGRADED"
        elif change == "snapshot":
            snapshots[position]["is_degraded"] = True
        else:
            snapshots[position]["rows"] = ()

    walkers = [_spy(monkeypatch, name) for name in WALKERS]
    run = _run(risk_fixture_index=_risk(edit))
    for walker in walkers:
        walker.assert_not_called()
    (target,) = run.targets
    assert (target.quality, target.next_action) == (quality, action)
    assert (target.outcome, target.handoff_status, target.driver_status) == ("ASSESSED", "PROCEED_WITH_CAVEAT", "NOT_ASSESSED")
    assert run.degraded and run.terminal_status == "COMPLETED_WITH_CAVEATS"


def test_short_calendar() -> None:
    risk, controls = build_case().risk.pack, build_case().controls.pack
    run = _run(
        risk_fixture_index=risk.model_copy(update={"calendar": CALENDAR[-30:], "snapshots": risk.snapshots[-30:]}).build_index(),
        controls_fixture_index=controls.model_copy(update={"calendar": CALENDAR[-30:], "snapshots": controls.snapshots[-30:]}).build_index(),
    )
    (target,) = run.targets
    assert run.profile_dates == CALENDAR[-30:]
    assert target.quant_interpretation is not None and target.time_series_assessment is not None and target.profile is not None
    assert target.profile.status == "OK" and target.profile.history_points_used == 30
    assert target.profile.volatility_regime != "INSUFFICIENT_HISTORY" and target.profile.volatility_change_flag != "INSUFFICIENT_HISTORY"
    assert (target.quality, target.handoff_status, target.next_action) == ("HISTORY_LIMITED", "PROCEED_WITH_CAVEAT", "REVIEW_HISTORY")
    assert run.degraded and run.terminal_status == "COMPLETED_WITH_CAVEATS"


def test_constant_series() -> None:
    run = _run(risk_fixture_index=_risk(lambda snapshots: [s["rows"][0].update(value=100.0) for s in snapshots]))
    (target,) = run.targets
    assert target.profile is not None and target.time_series_assessment is not None
    assert (target.profile.volatility_regime, target.profile.volatility_change_flag) == ("LOW", "STABLE")
    assert target.time_series_assessment.current_z_score is None
    assert set(target.time_series_assessment.caveat_codes) == {
        "ZERO_VARIANCE_BASELINE",
        "INSUFFICIENT_HISTORY_FOR_OUTLIER",
        "INSUFFICIENT_HISTORY_FOR_TREND",
    }
    assert (target.quality, target.driver_status) == ("USABLE", "UNCONFIRMED")
    assert (target.handoff_status, target.next_action) == ("PROCEED_WITH_CAVEAT", "REVIEW_MOVE")
    assert run.terminal_status == "COMPLETED_WITH_CAVEATS" and not run.degraded


def test_prior_values() -> None:
    zero = _run(risk_fixture_index=_risk(lambda s: s[-2]["rows"][0].update(value=0.0))).targets[0]
    assert zero.profile is not None
    assert (zero.profile.previous_value, zero.profile.delta_abs, zero.profile.delta_pct) == (0, 120, None)
    assert zero.quant_interpretation is not None and zero.time_series_assessment is not None
    assert (zero.quality, zero.handoff_status, zero.next_action) == ("USABLE", "READY_FOR_HANDOFF", "REQUEST_ATTRIBUTION")

    first_day = _run(as_of_date=CALENDAR[0], snapshot_id=f"DEMO-{CALENDAR[0]}")
    assert first_day.profile_dates == CALENDAR[:1]
    runs = {
        "no-row": (_run(risk_fixture_index=_risk(lambda s: s[-2].update(rows=()))), CALENDAR[-2]),
        "no-snapshot": (_run(risk_fixture_index=_risk(lambda s: s.pop(-2))), CALENDAR[-2]),
        "other-gaps": (_run(risk_fixture_index=_risk(lambda s: s[-2].update(rows=()), "history-gap")), CALENDAR[-2]),
        "first-date": (first_day, None),
    }
    for label, (run, compare_date) in runs.items():
        (target,) = run.targets
        assert target.profile is not None, label
        assert target.profile.compare_to_date == compare_date, label
        assert target.profile.previous_value is target.profile.delta_abs is target.profile.delta_pct is None, label
        assert (target.quality, target.next_action) == ("COMPARISON_MISSING", "VALIDATE_COMPARISON"), label
        assert target.quant_interpretation is target.time_series_assessment is None, label
        assert run.degraded, label
    other_gaps = runs["other-gaps"][0].targets[0]
    assert other_gaps.profile is not None and other_gaps.profile.status == "DEGRADED"


def _warn(snapshots: list[dict[str, Any]], **changes: Any) -> None:
    snapshots[-1]["rows"][3].update(check_state="WARN", reason_codes=("RECONCILIATION_WARN",), **changes)


@pytest.mark.parametrize(
    ("edit", "handoff", "action", "terminal", "error", "degraded"),
    [
        pytest.param(_warn, "PROCEED_WITH_CAVEAT", "REVIEW_CONTROL_CAVEATS", "COMPLETED_WITH_CAVEATS", None, False, id="warning"),
        pytest.param(
            lambda s: _warn(s, is_row_degraded=True),
            "PROCEED_WITH_CAVEAT",
            "REVIEW_CONTROL_CAVEATS",
            "COMPLETED_WITH_CAVEATS",
            None,
            True,
            id="degraded-assessment",
        ),
        pytest.param(
            lambda s: s[-1].update(rows=(*s[-1]["rows"][:3], s[-1]["rows"][4])),
            "HOLD_UNRESOLVED_TRUST",
            "RESOLVE_CONTROLS",
            "COMPLETED_WITH_CAVEATS",
            None,
            True,
            id="unknown-check",
        ),
        pytest.param(
            lambda s: s[-1].update(rows=()),
            "HOLD_INVESTIGATION_FAILED",
            "RETRY_INVESTIGATION",
            "FAILED_ALL_TARGETS",
            "MISSING_CONTROL_CONTEXT",
            False,
            id="missing-context",
        ),
        pytest.param(
            lambda s: s.pop(),
            "HOLD_INVESTIGATION_FAILED",
            "RETRY_INVESTIGATION",
            "FAILED_ALL_TARGETS",
            "MISSING_SNAPSHOT",
            False,
            id="missing-control-snapshot",
        ),
    ],
)
def test_control_outcomes(
    edit: Callable[[list[dict[str, Any]]], object],
    handoff: str,
    action: str,
    terminal: str,
    error: str | None,
    degraded: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    walkers = [_spy(monkeypatch, name) for name in WALKERS]
    run = _run(controls_fixture_index=_controls(edit, "failed"))
    (target,) = run.targets
    assert [walker.call_count for walker in walkers] == [int(handoff == "PROCEED_WITH_CAVEAT")] * 2
    assert target.control_handoff is not None and target.control_handoff.handoff_status == target.handoff_status == handoff
    assert (target.next_action, run.terminal_status, run.degraded) == (action, terminal, degraded)
    assert run.readiness_state == "READY"
    # The facts stay visible, whatever the control result.
    assert target.quality == "USABLE" and target.profile is not None and target.profile.current_value == 120
    assert target.history is not None and len(target.history.points) == 60
    if error is None:
        assert target.outcome == "ASSESSED" and target.service_error is None and target.assessment is not None
        assert target.assessment.assessment_status == ("DEGRADED" if degraded else "OK")
    else:
        assert target.outcome == "FAILED" and target.assessment is None
        assert target.service_error is not None and target.service_error.status_code == error


def test_control_hold_beats_a_bad_comparison() -> None:
    (target,) = _run("degraded-prior", controls_fixture_index=build_case("failed").controls).targets
    assert (target.quality, target.handoff_status) == ("COMPARISON_DEGRADED", "HOLD_BLOCKING_TRUST")
    assert target.next_action == "RESOLVE_CONTROLS"


@pytest.mark.parametrize("failing", [WALKERS[:1], WALKERS[1:], WALKERS])
def test_walker_errors(failing: tuple[str, ...], monkeypatch: pytest.MonkeyPatch) -> None:
    clean = _run().targets[0]
    for name in failing:
        monkeypatch.setattr(v2, name, lambda *args, **kwargs: ERROR)
    direct = _spy(monkeypatch, "get_risk_change_profile")
    run = _run()
    (target,) = run.targets
    assert (target.outcome, target.handoff_status, target.next_action) == ("FAILED", "HOLD_INVESTIGATION_FAILED", "RETRY_INVESTIGATION")
    assert run.terminal_status == "FAILED_ALL_TARGETS" and target.driver_status == "NOT_ASSESSED"
    assert target.control_handoff == clean.control_handoff and target.profile == clean.profile and target.history == clean.history
    assert target.service_error is None
    quant_failed, series_failed = WALKERS[0] in failing, WALKERS[1] in failing
    assert target.quant_service_error == (ERROR if quant_failed else None)
    assert target.time_series_service_error == (ERROR if series_failed else None)
    assert target.quant_interpretation == (None if quant_failed else clean.quant_interpretation)
    assert target.time_series_assessment == (None if series_failed else clean.time_series_assessment)
    assert direct.call_count == int(quant_failed and series_failed)


def test_lost_profile_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(v2, "get_risk_change_profile", lambda *args, **kwargs: ERROR)
    _assert_rejected(monkeypatch, "no profile", "failed")


def test_walker_error_with_mixed_success_across_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    original = v2.summarize_change
    monkeypatch.setattr(v2, "summarize_change", lambda node, *a, **kw: ERROR if node == BOOK else original(node, *a, **kw))
    run = _run(**_two_targets())
    assert [t.outcome for t in run.targets] == ["ASSESSED", "FAILED"]
    assert [t.next_action for t in run.targets] == ["REQUEST_ATTRIBUTION", "RETRY_INVESTIGATION"]
    assert run.terminal_status == "COMPLETED_WITH_FAILURES" and run.partial and run.assessed_count == 1
    assert run.targets[1].quant_service_error == ERROR and run.targets[1].time_series_assessment is not None


def _alter_point(history: Any, **changes: Any) -> Any:
    return history.model_copy(update={"points": (*history.points[:-2], history.points[-2].model_copy(update=changes), history.points[-1])})


CONTRADICTIONS: list[Any] = [
    pytest.param(
        "failed",
        "assess_integrity",
        lambda a: a.model_copy(update={"trust_state": TrustState.TRUSTED}),
        "contradicts its checks",
        id="false-trust",
    ),
    pytest.param(
        "failed",
        "assess_integrity",
        lambda a: _genuine_assessment(a.node_ref, **_with_copies(node_ref=BOOK)),
        "does not match the pinned (snapshot|records)",
        id="clean-assessment-for-failed-controls",
    ),
    pytest.param(
        "jump",
        "get_risk_summary",
        lambda s: s.model_copy(update={"data_version": "other"}),
        "summary disagrees with the pinned",
        id="altered-summary",
    ),
    pytest.param(
        "jump",
        "get_risk_history",
        lambda h: h.model_copy(update={"points": h.points[1:]}),
        "history does not match the pinned",
        id="omitted-history",
    ),
    pytest.param(
        "jump", "get_risk_history", lambda h: _alter_point(h, snapshot_id="other"), "history does not match the pinned", id="foreign-history"
    ),
    pytest.param(
        "degraded-prior",
        "get_risk_history",
        lambda h: _alter_point(h, status=SummaryStatus.OK),
        "history does not match the pinned",
        id="hidden-degradation",
    ),
]


@pytest.mark.parametrize("affected", [RATES, BOOK], ids=["only-target", "last-of-two"])
@pytest.mark.parametrize(("key", "name", "alter", "match"), CONTRADICTIONS)
def test_contradictory_evidence_reaches_no_analytical_walker(
    key: str, name: str, alter: Callable[[Any], Any], match: str, affected: NodeRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A contradiction in the last target also stops the run before any target is interpreted."""
    original = getattr(v2, name)

    def call(node: NodeRef, *args: Any, **kwargs: Any) -> Any:
        genuine = original(node, *args, **kwargs)
        return alter(genuine) if node == affected else genuine

    monkeypatch.setattr(v2, name, call)
    changes = _two_targets(key) if affected == BOOK else {}
    if key == "failed" and affected == BOOK:
        # Only the last target has a failed check, so the first one is eligible.
        failed = [{**row, "node_ref": BOOK} for row in build_case(key).controls.pack.model_dump()["snapshots"][-1]["rows"]]
        changes["controls_fixture_index"] = _controls(lambda s: s[-1].update(rows=(*s[-1]["rows"], *failed)))
    _assert_rejected(monkeypatch, match, key, **changes)


@pytest.mark.parametrize("mismatch", ["scope", "measure", "date", "snapshot"])
def test_assessment_of_another_target_raises(mismatch: str, monkeypatch: pytest.MonkeyPatch) -> None:
    changes: dict[str, Any] = {}
    if mismatch == "scope":
        changes = _with_copies(node_ref=BOOK)
        other = _genuine_assessment(BOOK, **changes)
    elif mismatch == "measure":
        changes = _with_copies(measure_type=MeasureType.ES_97_5)
        other = _genuine_assessment(measure=MeasureType.ES_97_5, **changes)
    elif mismatch == "date":
        # A genuine assessment of another date also has another snapshot, so change the date alone.
        other = _genuine_assessment().model_copy(update={"as_of_date": CALENDAR[-2]})
    else:
        other = _genuine_assessment().model_copy(update={"snapshot_id": "DEMO-OTHER"})
    if changes:
        validate_assessment(other, controls_fixture_index=changes["controls_fixture_index"])
    monkeypatch.setattr(v2, "assess_integrity", lambda *args, **kwargs: other)
    later = [_spy(monkeypatch, name) for name in ("validate_assessment", "_build_handoff_entry")]
    _assert_rejected(monkeypatch, "control assessment is not for the requested target", **changes)
    for spy in later:
        spy.assert_not_called()


def _alter_first_check(assessment: IntegrityAssessment, **changes: Any) -> dict[str, Any]:
    first, *rest = assessment.check_results
    return {"check_results": (first.model_copy(update=changes), *rest)}


@pytest.mark.parametrize(
    "alter",
    [
        pytest.param(lambda a: {"trust_state": "TRUSTED"}, id="text-trust-state"),
        pytest.param(lambda a: {"assessment_status": "OK"}, id="text-assessment-status"),
        pytest.param(lambda a: {"measure_type": "VAR_1D_99"}, id="text-measure"),
        pytest.param(lambda a: {"as_of_date": "2026-03-27"}, id="text-date"),
        pytest.param(lambda a: {"node_ref": a.node_ref.model_dump()}, id="dict-node"),
        pytest.param(lambda a: _alter_first_check(a, check_state="PASS"), id="text-nested-check-state"),
        pytest.param(lambda a: {"check_results": set(a.check_results)}, id="set-of-checks"),
        pytest.param(lambda a: {"check_results": frozenset(a.check_results)}, id="frozenset-of-checks"),
        pytest.param(lambda a: {"node_level": None}, id="null-level"),
        pytest.param(lambda a: {"hierarchy_scope": None}, id="null-hierarchy"),
        pytest.param(lambda a: {"legal_entity_id": None}, id="null-entity"),
        pytest.param(lambda a: {"node_level": None, "hierarchy_scope": None, "legal_entity_id": None}, id="null-scope-fields"),
    ],
)
def test_assessment_invalid_against_its_model_raises(alter: Callable[[IntegrityAssessment], dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    genuine = _genuine_assessment()
    altered = genuine.model_copy(update=alter(genuine))
    monkeypatch.setattr(v2, "assess_integrity", lambda *args, **kwargs: altered)
    later = [_spy(monkeypatch, name) for name in ("validate_assessment", "_build_handoff_entry")]
    _assert_rejected(monkeypatch, None)
    for spy in later:
        spy.assert_not_called()


def test_assessment_model_is_checked_before_its_target(monkeypatch: pytest.MonkeyPatch) -> None:
    altered = _genuine_assessment().model_copy(update={"trust_state": "TRUSTED", "snapshot_id": "DEMO-OTHER"})
    monkeypatch.setattr(v2, "assess_integrity", lambda *args, **kwargs: altered)
    _assert_rejected(monkeypatch, "Expected `enum`")


@pytest.mark.parametrize("key", CASE_LABELS)
def test_genuine_assessments_pass_unchanged(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    returned: list[object] = []
    original = v2.assess_integrity

    def keep(*args: Any, **kwargs: Any) -> object:
        returned.append(original(*args, **kwargs))
        return returned[-1]

    monkeypatch.setattr(v2, "assess_integrity", keep)
    carried = [target.assessment for target in _run(key).targets if target.assessment is not None]
    assert carried == returned
    assert all(kept is given for kept, given in zip(carried, returned, strict=True))


@pytest.mark.parametrize("other_failed", [False, True])
@pytest.mark.parametrize(
    ("name", "other", "changes"),
    [
        ("summarize_change", "assess_time_series", {"significance": "INSUFFICIENT_DATA"}),
        ("summarize_change", "assess_time_series", {"walker_version": "v0"}),
        ("assess_time_series", "summarize_change", {"current_z_score": None}),
        ("assess_time_series", "summarize_change", {"walker_version": "v0"}),
    ],
)
def test_inconsistent_walker_result_raises(
    name: str, other: str, changes: dict[str, Any], other_failed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = getattr(v2, name)

    def alter(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        return type(result).model_validate({**result.model_dump(), **changes})

    monkeypatch.setattr(v2, name, alter)
    if other_failed:
        monkeypatch.setattr(v2, other, lambda *args, **kwargs: ERROR)
    event = _spy(monkeypatch, "emit_operation")
    with pytest.raises(ValueError, match="does not follow from its profile") as raised:
        _run()
    # The run makes this check itself, before it builds the target result.
    assert raised.type is ValueError
    event.assert_not_called()


def test_unequal_walker_profiles_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _run("flat").targets[0].time_series_assessment
    assert other is not None
    other.validate_for_handoff()
    monkeypatch.setattr(v2, "assess_time_series", lambda *args, **kwargs: other)
    event = _spy(monkeypatch, "emit_operation")
    with pytest.raises(ValueError, match="walkers returned different profiles"):
        _run()
    event.assert_not_called()


@pytest.mark.parametrize("source", ["walkers", "one-walker", "both-walkers-failed", "hold", "unusable"])
@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"volatility_regime": VolatilityRegime.HIGH}, "volatility classifications disagree"),
        ({"volatility_change_flag": VolatilityChangeFlag.STABLE}, "volatility classifications disagree"),
        ({"data_version": "other"}, "profile disagrees with the selected risk summary"),
        ({"rolling_mean": 99.0}, "profile disagrees with the selected risk summary"),
    ],
)
def test_altered_live_profile_raises_without_event(source: str, changes: dict[str, Any], match: str, monkeypatch: pytest.MonkeyPatch) -> None:
    original = v2.get_risk_change_profile

    def altered(*args: Any, **kwargs: Any) -> Any:
        return original(*args, **kwargs).model_copy(update=changes)

    if source in ("walkers", "one-walker"):
        # Both walkers interpret the same altered profile, so their own checks pass.
        monkeypatch.setattr(quant_walker, "get_risk_change_profile", altered)
        monkeypatch.setattr(series_walker, "get_risk_change_profile", altered)
    else:
        monkeypatch.setattr(v2, "get_risk_change_profile", altered)
    failing = {"one-walker": WALKERS[:1], "both-walkers-failed": WALKERS}.get(source, ())
    for name in failing:
        monkeypatch.setattr(v2, name, lambda *args, **kwargs: ERROR)
    event = _spy(monkeypatch, "emit_operation")
    with pytest.raises(ValueError, match=match):
        _run({"hold": "failed", "unusable": "degraded-prior"}.get(source, "jump"))
    event.assert_not_called()
