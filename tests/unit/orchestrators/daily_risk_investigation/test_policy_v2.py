"""Routing tables (PRD-5.1-v2 "Routing and trust gate"). The first matching row decides."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone
from itertools import product

import pytest

from scripts.daily_var_fixtures import CALENDAR, MEASURE, RATES, build_case
from src.modules.controls_integrity import AssessmentStatus, IntegrityAssessment, get_integrity_assessment
from src.modules.risk_analytics import RiskChangeProfile, get_profile_dates, get_risk_change_profile, get_risk_history
from src.modules.risk_analytics.contracts import RiskHistorySeries, RiskSummary, SummaryStatus, VolatilityChangeFlag, VolatilityRegime
from src.modules.risk_analytics.fixtures import FixtureRow, FixtureSnapshot, RiskSummaryFixturePack
from src.orchestrators.daily_risk_investigation import HandoffStatus, ReadinessState, TerminalRunStatus
from src.orchestrators.daily_risk_investigation.contracts_v2 import TargetResultV2
from src.orchestrators.daily_risk_investigation.policy_v2 import (
    DriverStatus,
    NextAction,
    RiskQuality,
    TargetOutcome,
    allow_analysis,
    comparison_quality,
    driver_status,
    final_handoff,
    follow_up,
    generated_at,
    is_degraded,
    is_partial,
    terminal_status,
)
from src.walkers.quant import QuantCaveatCode, QuantInterpretation, SignificanceLevel, summarize_change
from src.walkers.time_series import TimeSeriesAssessment, TimeSeriesCaveatCode, assess_time_series

READY = HandoffStatus.READY_FOR_HANDOFF
CAVEAT = HandoffStatus.PROCEED_WITH_CAVEAT
BLOCKED = HandoffStatus.HOLD_BLOCKING_TRUST
UNRESOLVED = HandoffStatus.HOLD_UNRESOLVED_TRUST
FAILED = HandoffStatus.HOLD_INVESTIGATION_FAILED
HOLDS = (BLOCKED, UNRESOLVED, FAILED)
USABLE = RiskQuality.USABLE
LIMITED = RiskQuality.HISTORY_LIMITED
Facts = tuple[RiskChangeProfile, RiskHistorySeries, tuple[date, ...]]


def _facts(
    values: Mapping[date, float] | None = None,
    *,
    dates: tuple[date, ...] = CALENDAR,
    as_of: date = CALENDAR[-1],
    missing: tuple[date, ...] = (),
    degraded_rows: tuple[date, ...] = (),
    degraded_snapshots: tuple[date, ...] = (),
) -> Facts:
    """Read one test-local pack through the merged risk service."""
    series = {row.as_of_date: row.rows[0].value for row in build_case().risk.pack.snapshots} | dict(values or {})
    snapshots = []
    for day in dates:
        status = SummaryStatus.DEGRADED if day in degraded_rows else SummaryStatus.OK
        row = FixtureRow(node_ref=RATES, measure_type=MEASURE, value=series[day], status=status)
        snapshots.append(
            FixtureSnapshot(snapshot_id=f"T-{day}", as_of_date=day, is_degraded=day in degraded_snapshots, rows=() if day in missing else (row,))
        )
    index = RiskSummaryFixturePack(service_version="s", data_version="d", calendar=dates, snapshots=tuple(snapshots)).build_index()
    window = get_profile_dates(as_of, fixture_index=index)
    profile = get_risk_change_profile(RATES, MEASURE, as_of, snapshot_id=f"T-{as_of}", fixture_index=index)
    history = get_risk_history(RATES, MEASURE, window[0], window[-1], snapshot_id=f"T-{as_of}", fixture_index=index)
    assert isinstance(profile, RiskChangeProfile)
    assert isinstance(history, RiskHistorySeries)
    return profile, history, window


@pytest.fixture(scope="module")
def walkers() -> tuple[QuantInterpretation, TimeSeriesAssessment]:
    case = build_case()
    pins = {"snapshot_id": case.snapshot_id, "fixture_index": case.risk}
    quant = summarize_change(RATES, MEASURE, CALENDAR[-1], **pins)  # type: ignore[arg-type]
    series = assess_time_series(RATES, MEASURE, CALENDAR[-1], **pins)  # type: ignore[arg-type]
    assert isinstance(quant, QuantInterpretation) and not quant.caveats
    assert isinstance(series, TimeSeriesAssessment) and not series.caveat_codes
    return quant, series


def _assessment(**changes: object) -> IntegrityAssessment:
    case = build_case()
    found = get_integrity_assessment(
        RATES, MEASURE, CALENDAR[-1], snapshot_id=case.snapshot_id, risk_fixture_index=case.risk, controls_fixture_index=case.controls
    )
    assert isinstance(found, IntegrityAssessment)
    return found.model_copy(update=changes)


def _target(
    outcome: TargetOutcome,
    handoff: HandoffStatus | None = None,
    quality: RiskQuality = USABLE,
    assessment: IntegrityAssessment | None = None,
) -> TargetResultV2:
    """Carry only what a run-level rule reads. test_contracts_v2 covers valid targets."""
    return TargetResultV2.model_construct(outcome=outcome, handoff_status=handoff, quality=quality, assessment=assessment)


ASSESSED_READY = _target(TargetOutcome.ASSESSED, READY)
ASSESSED_CAVEAT = _target(TargetOutcome.ASSESSED, CAVEAT)
ASSESSED_HELD = _target(TargetOutcome.ASSESSED, BLOCKED)
FAILED_TARGET = _target(TargetOutcome.FAILED, FAILED)
EXCLUDED_TARGET = _target(TargetOutcome.EXCLUDED, quality=RiskQuality.UNAVAILABLE)
SKIPPED_TARGET = _target(TargetOutcome.SKIPPED, quality=RiskQuality.UNAVAILABLE)

CURRENT, PRIOR, GAP = CALENDAR[-1], CALENDAR[-2], CALENDAR[30]


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        pytest.param({}, "USABLE", id="complete"),
        pytest.param({"values": {PRIOR: 0.0}}, "USABLE", id="zero-prior-is-present"),
        pytest.param({"degraded_rows": (CURRENT,)}, "CURRENT_DEGRADED", id="current-row"),
        pytest.param({"degraded_snapshots": (CURRENT,)}, "CURRENT_DEGRADED", id="current-snapshot"),
        pytest.param({"degraded_rows": (CURRENT,), "missing": (PRIOR,)}, "CURRENT_DEGRADED", id="current-before-missing-prior"),
        pytest.param({"degraded_rows": (CURRENT, PRIOR)}, "CURRENT_DEGRADED", id="current-before-degraded-prior"),
        pytest.param({"as_of": CALENDAR[0]}, "COMPARISON_MISSING", id="no-prior-date"),
        pytest.param({"missing": (PRIOR,)}, "COMPARISON_MISSING", id="missing-prior"),
        pytest.param({"missing": (PRIOR, GAP)}, "COMPARISON_MISSING", id="missing-prior-and-gap"),
        pytest.param({"degraded_rows": (PRIOR,)}, "COMPARISON_DEGRADED", id="degraded-prior"),
        pytest.param({"degraded_snapshots": (PRIOR,), "missing": (GAP,)}, "COMPARISON_DEGRADED", id="degraded-prior-and-gap"),
        pytest.param({"missing": (GAP,)}, "HISTORY_LIMITED", id="history-gap"),
        pytest.param({"degraded_rows": (GAP,)}, "HISTORY_LIMITED", id="degraded-history"),
        pytest.param({"dates": CALENDAR[1:]}, "HISTORY_LIMITED", id="59-dates"),
    ],
)
def test_risk_quality_first_matching_row(facts: dict[str, object], expected: str) -> None:
    profile, history, dates = _facts(**facts)  # type: ignore[arg-type]
    assert comparison_quality(profile, history, dates) == expected


def test_risk_quality_reads_both_statuses_and_the_current_point() -> None:
    profile, history, dates = _facts()
    assert comparison_quality(profile.model_copy(update={"status": SummaryStatus.DEGRADED}), history, dates) == LIMITED
    assert comparison_quality(profile, history.model_copy(update={"status": SummaryStatus.PARTIAL}), dates) == LIMITED
    with pytest.raises(ValueError, match="no observation for the current date"):
        comparison_quality(profile, history.model_copy(update={"points": history.points[:-1]}), dates)


@pytest.mark.parametrize(
    "change",
    [
        {"volatility_regime": VolatilityRegime.INSUFFICIENT_HISTORY},
        {"volatility_change_flag": VolatilityChangeFlag.INSUFFICIENT_HISTORY},
    ],
)
def test_volatility_classification_limits_only_a_profile(change: dict[str, object]) -> None:
    profile, history, dates = _facts()
    limited = profile.model_copy(update=change)
    summary = RiskSummary(**{name: getattr(limited, name) for name in RiskSummary.model_fields})
    assert comparison_quality(limited, history, dates) == LIMITED
    assert comparison_quality(summary, history, dates) == USABLE


def test_walker_eligibility_matrix() -> None:
    eligible = {(control, quality) for control, quality in product(HandoffStatus, RiskQuality) if allow_analysis(control, quality)}
    assert eligible == {(READY, USABLE), (READY, LIMITED), (CAVEAT, USABLE), (CAVEAT, LIMITED)}


def test_final_handoff_first_matching_row(walkers: tuple[QuantInterpretation, TimeSeriesAssessment]) -> None:
    quant, series = walkers
    noted_quant = quant.model_copy(update={"caveats": (QuantCaveatCode.PROFILE_DEGRADED,)})
    noted_series = series.model_copy(update={"caveat_codes": (TimeSeriesCaveatCode.ZERO_VARIANCE_BASELINE,)})

    for control in HandoffStatus:
        assert final_handoff(control, USABLE, True, quant, None) == FAILED
    for control, quality in product((*HOLDS, CAVEAT), RiskQuality):
        assert final_handoff(control, quality, False, None, None) == control
    for quality in set(RiskQuality) - {USABLE}:
        assert final_handoff(READY, quality, False, None, None) == CAVEAT
    assert final_handoff(READY, USABLE, False, noted_quant, series) == CAVEAT
    assert final_handoff(READY, USABLE, False, quant, noted_series) == CAVEAT
    assert final_handoff(READY, USABLE, False, quant, series) == READY


def test_follow_up_action_first_matching_row(walkers: tuple[QuantInterpretation, TimeSeriesAssessment]) -> None:
    high, moderate, low = (walkers[0].model_copy(update={"significance": level}) for level in ("HIGH", "MODERATE", "LOW"))
    assessed, failed = TargetOutcome.ASSESSED, TargetOutcome.FAILED

    assert follow_up(TargetOutcome.SKIPPED, None, RiskQuality.UNAVAILABLE, None) == NextAction.RESTORE_READINESS
    assert follow_up(TargetOutcome.EXCLUDED, None, RiskQuality.UNAVAILABLE, None) == NextAction.RESTORE_TARGET
    for hold in (BLOCKED, UNRESOLVED):
        assert follow_up(assessed, hold, RiskQuality.CURRENT_DEGRADED, None) == NextAction.RESOLVE_CONTROLS
        assert follow_up(failed, hold, USABLE, None) == NextAction.RESOLVE_CONTROLS
    assert follow_up(failed, FAILED, RiskQuality.CURRENT_DEGRADED, None) == NextAction.RETRY_INVESTIGATION
    assert follow_up(failed, READY, USABLE, high) == NextAction.RETRY_INVESTIGATION
    assert follow_up(assessed, CAVEAT, RiskQuality.CURRENT_DEGRADED, None) == NextAction.VALIDATE_CURRENT
    assert follow_up(assessed, CAVEAT, RiskQuality.COMPARISON_MISSING, None) == NextAction.VALIDATE_COMPARISON
    assert follow_up(assessed, CAVEAT, RiskQuality.COMPARISON_DEGRADED, None) == NextAction.VALIDATE_COMPARISON
    assert follow_up(assessed, CAVEAT, LIMITED, high) == NextAction.REVIEW_CONTROL_CAVEATS
    assert follow_up(assessed, READY, LIMITED, high) == NextAction.REVIEW_HISTORY
    assert follow_up(assessed, READY, USABLE, high) == NextAction.REQUEST_ATTRIBUTION
    assert follow_up(assessed, READY, USABLE, moderate) == NextAction.REQUEST_ATTRIBUTION
    assert follow_up(assessed, READY, USABLE, low) == NextAction.REVIEW_MOVE


def test_held_target_never_requests_attribution(walkers: tuple[QuantInterpretation, TimeSeriesAssessment]) -> None:
    quants = [None, *(walkers[0].model_copy(update={"significance": level}) for level in SignificanceLevel)]
    for hold, quality, quant, outcome in product(HOLDS, RiskQuality, quants, (TargetOutcome.ASSESSED, TargetOutcome.FAILED)):
        assert follow_up(outcome, hold, quality, quant) in (NextAction.RESOLVE_CONTROLS, NextAction.RETRY_INVESTIGATION)
        for failed, series in product((True, False), (None, walkers[1])):
            assert final_handoff(hold, quality, failed, quant, series) in HOLDS


@pytest.mark.parametrize(
    ("targets", "expected"),
    [
        pytest.param((ASSESSED_READY, ASSESSED_READY), "COMPLETED", id="all-ready"),
        pytest.param((ASSESSED_READY, ASSESSED_CAVEAT), "COMPLETED_WITH_CAVEATS", id="caveat"),
        pytest.param((ASSESSED_HELD,), "COMPLETED_WITH_CAVEATS", id="hold"),
        pytest.param((ASSESSED_READY, EXCLUDED_TARGET), "COMPLETED_WITH_CAVEATS", id="excluded"),
        pytest.param((ASSESSED_CAVEAT, FAILED_TARGET, EXCLUDED_TARGET), "COMPLETED_WITH_FAILURES", id="failure-before-caveat"),
        pytest.param((EXCLUDED_TARGET, EXCLUDED_TARGET), "FAILED_ALL_TARGETS", id="all-excluded"),
        pytest.param((FAILED_TARGET, EXCLUDED_TARGET), "FAILED_ALL_TARGETS", id="failed-none-assessed"),
    ],
)
def test_terminal_status_first_matching_row(targets: tuple[TargetResultV2, ...], expected: str) -> None:
    assert terminal_status(ReadinessState.READY, targets) == expected
    assert terminal_status(ReadinessState.BLOCKED, targets) == TerminalRunStatus.BLOCKED_READINESS


def test_driver_status_needs_both_interpretations(walkers: tuple[QuantInterpretation, TimeSeriesAssessment]) -> None:
    quant, series = walkers
    assert driver_status(quant, series) == DriverStatus.UNCONFIRMED
    for pair in ((quant, None), (None, series), (None, None)):
        assert driver_status(*pair) == DriverStatus.NOT_ASSESSED


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        (("FAILED", "EXCLUDED"), False),
        (("SKIPPED", "SKIPPED"), False),
        (("ASSESSED", "ASSESSED"), False),
        (("ASSESSED", "FAILED"), True),
        (("EXCLUDED", "ASSESSED"), True),
        (("ASSESSED", "SKIPPED"), True),
    ],
)
def test_partial_needs_some_but_not_all_assessed(outcomes: tuple[str, ...], expected: bool) -> None:
    assert is_partial(tuple(TargetOutcome(outcome) for outcome in outcomes)) is expected


def test_degraded_flag_ignores_unselected_targets() -> None:
    assert is_degraded((ASSESSED_READY, EXCLUDED_TARGET, SKIPPED_TARGET)) is False
    for quality in set(RiskQuality) - {USABLE}:
        for outcome in (TargetOutcome.ASSESSED, TargetOutcome.FAILED):
            assert is_degraded((ASSESSED_READY, _target(outcome, quality=quality))) is True
    degraded = _assessment(assessment_status=AssessmentStatus.DEGRADED)
    assert is_degraded((_target(TargetOutcome.ASSESSED, CAVEAT, assessment=degraded),)) is True
    assert is_degraded((_target(TargetOutcome.ASSESSED, READY, assessment=_assessment()),)) is False


def test_generated_at_uses_latest_assessment_or_fixed_time() -> None:
    early, late = datetime(2026, 3, 27, 9, tzinfo=timezone.utc), datetime(2026, 3, 27, 12, tzinfo=timezone.utc)
    targets = tuple(_target(TargetOutcome.ASSESSED, READY, assessment=_assessment(generated_at=time)) for time in (late, early))
    assert generated_at((*targets, EXCLUDED_TARGET), CALENDAR[-1]) == late
    assert generated_at((FAILED_TARGET,), CALENDAR[-1]) == datetime(2026, 3, 27, 18, tzinfo=timezone.utc)


def test_v2_enums_are_closed() -> None:
    assert {item.value for item in TargetOutcome} == {"ASSESSED", "FAILED", "EXCLUDED", "SKIPPED"}
    assert {item.value for item in DriverStatus} == {"UNCONFIRMED", "NOT_ASSESSED"}
    assert {item.value for item in RiskQuality} == {
        "UNAVAILABLE",
        "CURRENT_DEGRADED",
        "COMPARISON_MISSING",
        "COMPARISON_DEGRADED",
        "HISTORY_LIMITED",
        "USABLE",
    }
    assert {item.value for item in NextAction} == {
        "RESTORE_READINESS",
        "RESTORE_TARGET",
        "RESOLVE_CONTROLS",
        "RETRY_INVESTIGATION",
        "VALIDATE_CURRENT",
        "VALIDATE_COMPARISON",
        "REVIEW_CONTROL_CAVEATS",
        "REVIEW_HISTORY",
        "REQUEST_ATTRIBUTION",
        "REVIEW_MOVE",
    }
