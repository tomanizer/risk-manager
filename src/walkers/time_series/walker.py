"""Time Series Walker v1 entry point and classification rules (PRD-4.3).

``_interpret`` is the only implementation of the rules. ``assess_time_series`` and
``TimeSeriesAssessment.validate_for_handoff`` both use it. Any change to a threshold,
precedence or vocabulary mapping requires a new ``WALKER_VERSION``.
"""

from __future__ import annotations

from datetime import date

from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, SummaryStatus, VolatilityChangeFlag, VolatilityRegime
from src.modules.risk_analytics.fixtures import FixtureIndex
from src.shared import ServiceError
from src.shared.telemetry import emit_operation, node_ref_log_dict, status_string, timer_start

from .contracts import OutlierFlag, RegimeChangeSignal, TimeSeriesAssessment, TimeSeriesCaveatCode, TimeSeriesConfidence, TrendAssessment

WALKER_VERSION = "time_series-v1.0.0"


def _level(score: float | None) -> TrendAssessment:
    if score is None:
        return TrendAssessment.INSUFFICIENT_HISTORY
    if score >= 3:
        return TrendAssessment.EXTREME_ELEVATED_VS_BASELINE
    if score <= -3:
        return TrendAssessment.EXTREME_SUPPRESSED_VS_BASELINE
    if score >= 1:
        return TrendAssessment.ELEVATED_VS_BASELINE
    if score <= -1:
        return TrendAssessment.SUPPRESSED_VS_BASELINE
    return TrendAssessment.NEAR_BASELINE


def _outlier(score: float | None) -> OutlierFlag:
    if score is None:
        return OutlierFlag.INSUFFICIENT_HISTORY
    if abs(score) >= 3:
        return OutlierFlag.EXTREME_OUTLIER
    if abs(score) >= 2:
        return OutlierFlag.OUTLIER
    return OutlierFlag.NOT_OUTLIER


def _regime_signal(profile: RiskChangeProfile) -> RegimeChangeSignal:
    regime, direction = profile.volatility_regime, profile.volatility_change_flag
    if regime == VolatilityRegime.INSUFFICIENT_HISTORY or direction == VolatilityChangeFlag.INSUFFICIENT_HISTORY:
        return RegimeChangeSignal.INSUFFICIENT_HISTORY
    if direction == VolatilityChangeFlag.STABLE:
        return RegimeChangeSignal.STABLE_REGIME
    if regime in (VolatilityRegime.ELEVATED, VolatilityRegime.HIGH):
        return RegimeChangeSignal.REGIME_SHIFTING
    return RegimeChangeSignal.VOLATILITY_TRENDING


def _confidence(profile: RiskChangeProfile) -> TimeSeriesConfidence:
    count = profile.history_points_used
    if count is None or count < 5:
        return TimeSeriesConfidence.INSUFFICIENT
    if profile.status == SummaryStatus.DEGRADED or count < 20:
        return TimeSeriesConfidence.LOW
    if profile.status == SummaryStatus.MISSING_COMPARE or count < 40:
        return TimeSeriesConfidence.MEDIUM
    if profile.status == SummaryStatus.OK and profile.volatility_regime != VolatilityRegime.INSUFFICIENT_HISTORY:
        return TimeSeriesConfidence.HIGH
    return TimeSeriesConfidence.LOW


def _interpret(profile: RiskChangeProfile) -> TimeSeriesAssessment:
    """Apply every PRD-4.3 rule to one profile; raise ``ValueError`` if the score is not finite."""
    # The score is a signed distance from the baseline level, not a slope.
    mean, std = profile.rolling_mean, profile.rolling_std
    score = (profile.current_value - mean) / std if mean is not None and std is not None and std > 0 else None
    signal = _regime_signal(profile)
    caveats: list[TimeSeriesCaveatCode] = []
    if profile.status == SummaryStatus.DEGRADED:
        caveats.append(TimeSeriesCaveatCode.DEGRADED_UPSTREAM)
    if profile.status == SummaryStatus.MISSING_COMPARE:
        caveats.append(TimeSeriesCaveatCode.MISSING_COMPARE_POINT)
    if profile.status == SummaryStatus.MISSING_HISTORY:
        caveats.append(TimeSeriesCaveatCode.MISSING_HISTORY_WINDOW)
    if score is None:
        caveats.extend((TimeSeriesCaveatCode.INSUFFICIENT_HISTORY_FOR_OUTLIER, TimeSeriesCaveatCode.INSUFFICIENT_HISTORY_FOR_TREND))
    if signal == RegimeChangeSignal.INSUFFICIENT_HISTORY:
        caveats.append(TimeSeriesCaveatCode.INSUFFICIENT_HISTORY_FOR_VOLATILITY)
    if std == 0:
        caveats.append(TimeSeriesCaveatCode.ZERO_VARIANCE_BASELINE)
    return TimeSeriesAssessment(
        node_ref=profile.node_ref,
        measure_type=profile.measure_type,
        as_of_date=profile.as_of_date,
        compare_to_date=profile.compare_to_date,
        trend_assessment=_level(score),
        outlier_flag=_outlier(score),
        volatility_regime=profile.volatility_regime,
        volatility_direction=profile.volatility_change_flag,
        regime_change_signal=signal,
        current_z_score=score,
        confidence=_confidence(profile),
        caveat_codes=tuple(sorted(caveats)),
        risk_change_profile=profile,
        snapshot_id=profile.snapshot_id,
        walker_version=WALKER_VERSION,
        generated_at=profile.generated_at,
    )


def assess_time_series(
    node_ref: NodeRef,
    measure_type: MeasureType,
    as_of_date: date,
    compare_to_date: date | None = None,
    lookback_window: int = 60,
    require_complete: bool = False,
    snapshot_id: str | None = None,
    fixture_index: FixtureIndex | None = None,
) -> TimeSeriesAssessment | ServiceError:
    """Interpret one risk level against its own history, from one ``get_risk_change_profile`` call.

    Defaults mirror that service and must change in lockstep with it. A ``ServiceError``
    is returned unchanged and request-validation ``ValueError`` propagates. A finite
    profile whose score overflows binary64 also raises ``ValueError``.

    Each returned result emits one ``assess_time_series`` event. A call that raises emits none.
    """
    start_time = timer_start()
    profile = get_risk_change_profile(
        node_ref, measure_type, as_of_date, compare_to_date, lookback_window, require_complete, snapshot_id, fixture_index
    )
    # Interpret before emitting: a non-finite score raises and must leave no event.
    result = profile if isinstance(profile, ServiceError) else _interpret(profile)
    emit_operation(
        "assess_time_series",
        status=status_string(profile),
        start_time=start_time,
        include_trace_context=False,
        node_ref=node_ref_log_dict(node_ref),
        measure_type=measure_type,
        as_of_date=as_of_date,
        snapshot_id=snapshot_id,
        walker_version=WALKER_VERSION,
    )
    return result
