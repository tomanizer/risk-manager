"""Quant Walker v2 entry point and inference rules (PRD-4.2-v2).

``_interpret`` is the only implementation of the rules. They describe how large a
reported move is and whether its dispersion is elevated, never what caused it. Any
change to a cutoff, the tolerance, precedence or a vocabulary mapping requires a new
``QUANT_WALKER_VERSION``.
"""

from __future__ import annotations

from datetime import date

from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, SummaryStatus, VolatilityChangeFlag, VolatilityRegime
from src.modules.risk_analytics.fixtures import FixtureIndex
from src.shared import ServiceError
from src.shared.telemetry import emit_operation, node_ref_log_dict, timer_start

from .contracts import ChangeKind, ConfidenceLevel, InvestigationHint, NonEmptyStr, QuantCaveatCode, QuantInterpretation, SignificanceLevel

QUANT_WALKER_VERSION: NonEmptyStr = "v2.0.0"
# Absolute tolerance on the fraction at the inclusive percentage cutoffs only (PRD-4.2-v2 "Percentage cutoffs").
_FRACTION_TOLERANCE = 5e-16


def _meets_threshold(profile: RiskChangeProfile, *, sigma: float, fraction: float) -> bool:
    """Return whether either test passes. A missing or zero input disables only its own test."""
    return (
        profile.rolling_std is not None
        and profile.rolling_std > 0
        and profile.delta_abs is not None
        and abs(profile.delta_abs) >= sigma * profile.rolling_std
    ) or (profile.delta_pct is not None and abs(profile.delta_pct) >= fraction - _FRACTION_TOLERANCE)


def _change_kind(profile: RiskChangeProfile, material: bool, second_order: bool) -> ChangeKind:
    if (
        profile.delta_abs is None
        and profile.volatility_regime == VolatilityRegime.INSUFFICIENT_HISTORY
        and profile.volatility_change_flag == VolatilityChangeFlag.INSUFFICIENT_HISTORY
    ):
        return ChangeKind.INDETERMINATE
    if material:
        return ChangeKind.COMBINED if second_order else ChangeKind.FIRST_ORDER_DRIVEN
    return ChangeKind.SECOND_ORDER_DRIVEN if second_order else ChangeKind.NEUTRAL


def _significance(profile: RiskChangeProfile, material: bool) -> SignificanceLevel:
    if profile.delta_abs is None and profile.rolling_std in (None, 0) and profile.delta_pct is None:
        return SignificanceLevel.INSUFFICIENT_DATA
    if _meets_threshold(profile, sigma=2, fraction=0.20) or (material and profile.volatility_regime == VolatilityRegime.HIGH):
        return SignificanceLevel.HIGH
    return SignificanceLevel.MODERATE if material else SignificanceLevel.LOW


def _confidence(profile: RiskChangeProfile) -> ConfidenceLevel:
    if profile.status in (SummaryStatus.MISSING_COMPARE, SummaryStatus.MISSING_HISTORY):
        return ConfidenceLevel.LOW
    if (
        profile.status == SummaryStatus.OK
        and profile.volatility_regime != VolatilityRegime.INSUFFICIENT_HISTORY
        and profile.volatility_change_flag != VolatilityChangeFlag.INSUFFICIENT_HISTORY
    ):
        return ConfidenceLevel.HIGH
    return ConfidenceLevel.MEDIUM


def _interpret(profile: RiskChangeProfile) -> QuantInterpretation:
    """Apply every PRD-4.2-v2 inference rule to one profile."""
    material = _meets_threshold(profile, sigma=1, fraction=0.05)
    elevated = profile.volatility_regime in (VolatilityRegime.ELEVATED, VolatilityRegime.HIGH)
    rising = profile.volatility_change_flag == VolatilityChangeFlag.RISING
    significance = _significance(profile, material)

    caveats: list[QuantCaveatCode] = []
    hints: list[InvestigationHint] = []
    if profile.status == SummaryStatus.MISSING_COMPARE:
        caveats.append(QuantCaveatCode.COMPARE_POINT_MISSING)
        hints.append(InvestigationHint.INVESTIGATE_COMPARE_GAP)
    elif profile.status == SummaryStatus.MISSING_HISTORY:
        caveats.append(QuantCaveatCode.HISTORY_INSUFFICIENT)
        hints.append(InvestigationHint.INVESTIGATE_DATA_COMPLETENESS)
    elif profile.status == SummaryStatus.DEGRADED:
        caveats.append(QuantCaveatCode.PROFILE_DEGRADED)
        hints.append(InvestigationHint.INVESTIGATE_DATA_COMPLETENESS)
    if profile.volatility_regime == VolatilityRegime.INSUFFICIENT_HISTORY:
        caveats.append(QuantCaveatCode.VOLATILITY_REGIME_INDETERMINATE)
    if profile.volatility_change_flag == VolatilityChangeFlag.INSUFFICIENT_HISTORY:
        caveats.append(QuantCaveatCode.VOLATILITY_CHANGE_FLAG_INDETERMINATE)
    if elevated:
        hints.append(InvestigationHint.INVESTIGATE_VOLATILITY_REGIME)
    if rising:
        hints.append(InvestigationHint.INVESTIGATE_VOLATILITY_CHANGE)
    if significance == SignificanceLevel.HIGH:
        hints.append(InvestigationHint.INVESTIGATE_LARGE_FIRST_ORDER)

    return QuantInterpretation(
        risk_change_profile=profile,
        change_kind=_change_kind(profile, material, elevated or rising),
        significance=significance,
        confidence=_confidence(profile),
        caveats=tuple(sorted(caveats)),
        investigation_hints=tuple(sorted(hints)),
        walker_version=QUANT_WALKER_VERSION,
    )


def summarize_change(
    node_ref: NodeRef,
    measure_type: MeasureType,
    as_of_date: date,
    compare_to_date: date | None = None,
    lookback_window: int = 60,
    require_complete: bool = False,
    snapshot_id: str | None = None,
    fixture_index: FixtureIndex | None = None,
) -> QuantInterpretation | ServiceError:
    """Interpret one reported change from one ``get_risk_change_profile`` call.

    Defaults mirror that service and must change in lockstep with it. The profile is
    carried unchanged as evidence. A ``ServiceError`` is returned unchanged and
    request-validation ``ValueError`` propagates.

    Each returned result emits one ``summarize_change`` event. A call that raises emits none.
    """
    start_time = timer_start()
    profile = get_risk_change_profile(
        node_ref, measure_type, as_of_date, compare_to_date, lookback_window, require_complete, snapshot_id, fixture_index
    )
    result = profile if isinstance(profile, ServiceError) else _interpret(profile)
    emit_operation(
        "summarize_change",
        status=result.status_code if isinstance(result, ServiceError) else result.risk_change_profile.status.value,
        start_time=start_time,
        include_trace_context=False,
        node_ref=node_ref_log_dict(node_ref),
        measure_type=measure_type,
        as_of_date=as_of_date,
        snapshot_id=snapshot_id,
        change_kind=None if isinstance(result, ServiceError) else result.change_kind,
        significance=None if isinstance(result, ServiceError) else result.significance,
        confidence=None if isinstance(result, ServiceError) else result.confidence,
    )
    return result
