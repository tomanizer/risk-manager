"""Pure routing rules for the v2 daily run (PRD-5.1-v2 "Routing and trust gate").

Each function is the only implementation of its rule. The live run and the
saved-result checks both call it. In every table the first matching row decides.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from src.modules.controls_integrity import AssessmentStatus
from src.modules.risk_analytics import PROFILE_WINDOW_DAYS, RiskChangeProfile
from src.modules.risk_analytics.contracts import RiskHistorySeries, RiskSummary, SummaryStatus, VolatilityChangeFlag, VolatilityRegime
from src.walkers.quant import QuantInterpretation, SignificanceLevel
from src.walkers.time_series import TimeSeriesAssessment

from .orchestrator import HandoffStatus, ReadinessState, TerminalRunStatus, _derive_generated_at

if TYPE_CHECKING:
    from .contracts_v2 import TargetResultV2


class TargetOutcome(StrEnum):
    """What happened to one requested target."""

    ASSESSED = "ASSESSED"
    FAILED = "FAILED"
    EXCLUDED = "EXCLUDED"
    SKIPPED = "SKIPPED"


class RiskQuality(StrEnum):
    """How far the pinned risk evidence can be used."""

    UNAVAILABLE = "UNAVAILABLE"
    CURRENT_DEGRADED = "CURRENT_DEGRADED"
    COMPARISON_MISSING = "COMPARISON_MISSING"
    COMPARISON_DEGRADED = "COMPARISON_DEGRADED"
    HISTORY_LIMITED = "HISTORY_LIMITED"
    USABLE = "USABLE"


class DriverStatus(StrEnum):
    """There is deliberately no confirmed value."""

    UNCONFIRMED = "UNCONFIRMED"
    NOT_ASSESSED = "NOT_ASSESSED"


class NextAction(StrEnum):
    """The one follow-up action for a reviewer."""

    RESTORE_READINESS = "RESTORE_READINESS"
    RESTORE_TARGET = "RESTORE_TARGET"
    RESOLVE_CONTROLS = "RESOLVE_CONTROLS"
    RETRY_INVESTIGATION = "RETRY_INVESTIGATION"
    VALIDATE_CURRENT = "VALIDATE_CURRENT"
    VALIDATE_COMPARISON = "VALIDATE_COMPARISON"
    REVIEW_CONTROL_CAVEATS = "REVIEW_CONTROL_CAVEATS"
    REVIEW_HISTORY = "REVIEW_HISTORY"
    REQUEST_ATTRIBUTION = "REQUEST_ATTRIBUTION"
    REVIEW_MOVE = "REVIEW_MOVE"


def comparison_quality(summary: RiskSummary, history: RiskHistorySeries, dates: tuple[date, ...]) -> RiskQuality:
    """Classify a selected target's evidence, already checked against its source.

    A plain RiskSummary gives the provisional quality, because it does not carry the
    volatility classifications. A RiskChangeProfile gives the recorded quality.
    Raises ValueError when the history has no observation for the current date.
    """
    points = {point.date: point for point in history.points}
    current = points.get(summary.as_of_date)
    if current is None:
        raise ValueError("history has no observation for the current date")
    prior = points.get(summary.compare_to_date) if summary.compare_to_date else None
    if current.status == SummaryStatus.DEGRADED:
        return RiskQuality.CURRENT_DEGRADED
    if prior is None:
        return RiskQuality.COMPARISON_MISSING
    if prior.status == SummaryStatus.DEGRADED:
        return RiskQuality.COMPARISON_DEGRADED
    if len(dates) < PROFILE_WINDOW_DAYS or summary.status != SummaryStatus.OK or history.status != SummaryStatus.OK:
        return RiskQuality.HISTORY_LIMITED
    if isinstance(summary, RiskChangeProfile) and (
        summary.volatility_regime == VolatilityRegime.INSUFFICIENT_HISTORY
        or summary.volatility_change_flag == VolatilityChangeFlag.INSUFFICIENT_HISTORY
    ):
        return RiskQuality.HISTORY_LIMITED
    return RiskQuality.USABLE


def allow_analysis(control: HandoffStatus, quality: RiskQuality) -> bool:
    """Return whether both analytical walkers must run. Otherwise neither may."""
    return control in (HandoffStatus.READY_FOR_HANDOFF, HandoffStatus.PROCEED_WITH_CAVEAT) and quality in (
        RiskQuality.USABLE,
        RiskQuality.HISTORY_LIMITED,
    )


def final_handoff(
    control: HandoffStatus, quality: RiskQuality, failed: bool, quant: QuantInterpretation | None, series: TimeSeriesAssessment | None
) -> HandoffStatus:
    """Combine the control handoff with later evidence for a selected target. A control hold is never released."""
    if failed:
        return HandoffStatus.HOLD_INVESTIGATION_FAILED
    if control != HandoffStatus.READY_FOR_HANDOFF:
        return control
    if quality != RiskQuality.USABLE or (quant is not None and quant.caveats) or (series is not None and series.caveat_codes):
        return HandoffStatus.PROCEED_WITH_CAVEAT
    return HandoffStatus.READY_FOR_HANDOFF


def driver_status(quant: QuantInterpretation | None, series: TimeSeriesAssessment | None) -> DriverStatus:
    return DriverStatus.UNCONFIRMED if quant is not None and series is not None else DriverStatus.NOT_ASSESSED


def follow_up(outcome: TargetOutcome, control: HandoffStatus | None, quality: RiskQuality, quant: QuantInterpretation | None) -> NextAction:
    """Choose the follow-up action. ``control`` is the control handoff status, null only for an unselected target."""
    if outcome == TargetOutcome.SKIPPED:
        return NextAction.RESTORE_READINESS
    if outcome == TargetOutcome.EXCLUDED:
        return NextAction.RESTORE_TARGET
    if control in (HandoffStatus.HOLD_BLOCKING_TRUST, HandoffStatus.HOLD_UNRESOLVED_TRUST):
        return NextAction.RESOLVE_CONTROLS
    # A control service error is a hold even if the caller passes the wrong outcome.
    if outcome == TargetOutcome.FAILED or control == HandoffStatus.HOLD_INVESTIGATION_FAILED:
        return NextAction.RETRY_INVESTIGATION
    if quality == RiskQuality.CURRENT_DEGRADED:
        return NextAction.VALIDATE_CURRENT
    if quality in (RiskQuality.COMPARISON_MISSING, RiskQuality.COMPARISON_DEGRADED):
        return NextAction.VALIDATE_COMPARISON
    if control == HandoffStatus.PROCEED_WITH_CAVEAT:
        return NextAction.REVIEW_CONTROL_CAVEATS
    if quality == RiskQuality.HISTORY_LIMITED:
        return NextAction.REVIEW_HISTORY
    if quant is not None and quant.significance in (SignificanceLevel.HIGH, SignificanceLevel.MODERATE):
        return NextAction.REQUEST_ATTRIBUTION
    return NextAction.REVIEW_MOVE


def terminal_status(readiness: ReadinessState, targets: tuple[TargetResultV2, ...]) -> TerminalRunStatus:
    if readiness == ReadinessState.BLOCKED:
        return TerminalRunStatus.BLOCKED_READINESS
    if all(target.outcome != TargetOutcome.ASSESSED for target in targets):
        return TerminalRunStatus.FAILED_ALL_TARGETS
    if any(target.outcome == TargetOutcome.FAILED for target in targets):
        return TerminalRunStatus.COMPLETED_WITH_FAILURES
    # An excluded target has no handoff, so it also counts as a caveat here.
    if any(target.handoff_status != HandoffStatus.READY_FOR_HANDOFF for target in targets):
        return TerminalRunStatus.COMPLETED_WITH_CAVEATS
    return TerminalRunStatus.COMPLETED


def is_partial(outcomes: tuple[TargetOutcome, ...]) -> bool:
    """Return whether at least one but not every requested target was assessed."""
    return 0 < outcomes.count(TargetOutcome.ASSESSED) < len(outcomes)


def is_degraded(targets: tuple[TargetResultV2, ...]) -> bool:
    """Return whether any control assessment is degraded or any selected target has unusable or limited evidence."""
    return any(
        (target.assessment is not None and target.assessment.assessment_status == AssessmentStatus.DEGRADED)
        or (target.outcome in (TargetOutcome.ASSESSED, TargetOutcome.FAILED) and target.quality != RiskQuality.USABLE)
        for target in targets
    )


def generated_at(targets: tuple[TargetResultV2, ...], as_of_date: date) -> datetime:
    """Return the latest control assessment time, or v1's fixed 18:00 UTC when there is none."""
    times = (target.assessment.generated_at for target in targets if target.assessment is not None)
    return max(times, default=_derive_generated_at((), as_of_date))
