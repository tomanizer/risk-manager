"""Time Series Walker v1 evidence and closed interpretation vocabularies."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from src.modules.risk_analytics import RiskChangeProfile
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, VolatilityChangeFlag, VolatilityRegime


class TrendAssessment(StrEnum):
    NEAR_BASELINE = "NEAR_BASELINE"
    ELEVATED_VS_BASELINE = "ELEVATED_VS_BASELINE"
    SUPPRESSED_VS_BASELINE = "SUPPRESSED_VS_BASELINE"
    EXTREME_ELEVATED_VS_BASELINE = "EXTREME_ELEVATED_VS_BASELINE"
    EXTREME_SUPPRESSED_VS_BASELINE = "EXTREME_SUPPRESSED_VS_BASELINE"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"


class OutlierFlag(StrEnum):
    NOT_OUTLIER = "NOT_OUTLIER"
    OUTLIER = "OUTLIER"
    EXTREME_OUTLIER = "EXTREME_OUTLIER"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"


class RegimeChangeSignal(StrEnum):
    STABLE_REGIME = "STABLE_REGIME"
    VOLATILITY_TRENDING = "VOLATILITY_TRENDING"
    REGIME_SHIFTING = "REGIME_SHIFTING"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"


class TimeSeriesConfidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class TimeSeriesCaveatCode(StrEnum):
    DEGRADED_UPSTREAM = "DEGRADED_UPSTREAM"
    INSUFFICIENT_HISTORY_FOR_OUTLIER = "INSUFFICIENT_HISTORY_FOR_OUTLIER"
    INSUFFICIENT_HISTORY_FOR_TREND = "INSUFFICIENT_HISTORY_FOR_TREND"
    INSUFFICIENT_HISTORY_FOR_VOLATILITY = "INSUFFICIENT_HISTORY_FOR_VOLATILITY"
    MISSING_COMPARE_POINT = "MISSING_COMPARE_POINT"
    MISSING_HISTORY_WINDOW = "MISSING_HISTORY_WINDOW"
    ZERO_VARIANCE_BASELINE = "ZERO_VARIANCE_BASELINE"


def _require_declared_fields_only(model: BaseModel, declared: type[BaseModel]) -> None:
    """Reject attributes that an unchecked copy or a subclass adds; model equality ignores them."""
    if type(model) is not declared or vars(model).keys() != declared.model_fields.keys() or model.model_extra:
        raise ValueError(f"{declared.__name__} must carry its declared fields and no undeclared attribute")


class TimeSeriesAssessment(BaseModel):
    """Walker interpretation carrying its upstream ``RiskChangeProfile`` as evidence.

    Construction enforces only the PRD-4.3 mirrored-field invariants, a null or finite
    score and a non-empty ``walker_version``. ``validate_for_handoff`` checks that the
    interpretive fields follow from the profile. ``trend_assessment`` describes a level
    relative to baseline, not a slope.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    node_ref: NodeRef
    measure_type: MeasureType
    as_of_date: date
    compare_to_date: date | None
    trend_assessment: TrendAssessment
    outlier_flag: OutlierFlag
    volatility_regime: VolatilityRegime
    volatility_direction: VolatilityChangeFlag
    regime_change_signal: RegimeChangeSignal
    current_z_score: float | None = Field(allow_inf_nan=False)
    confidence: TimeSeriesConfidence
    caveat_codes: tuple[TimeSeriesCaveatCode, ...] = ()
    risk_change_profile: RiskChangeProfile
    snapshot_id: str
    walker_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    generated_at: datetime

    @model_validator(mode="after")
    def validate_profile(self) -> TimeSeriesAssessment:
        profile = self.risk_change_profile
        for name in ("node_ref", "measure_type", "as_of_date", "compare_to_date", "volatility_regime", "snapshot_id", "generated_at"):
            if getattr(self, name) != getattr(profile, name):
                raise ValueError(f"{name} must mirror risk_change_profile")
        if self.volatility_direction != profile.volatility_change_flag:
            raise ValueError("volatility_direction must mirror risk_change_profile.volatility_change_flag")
        return self

    def validate_for_handoff(self) -> None:
        """Raise ``ValueError`` unless this assessment is exactly what its own profile yields.

        Applies the PRD-4.3 rules again to ``risk_change_profile`` and compares every field,
        including ``walker_version``. Makes no service call, emits no event and repairs nothing.
        It does not prove that the profile is authentic or correct, or why the figure moved.
        """
        # ``walker`` imports this module, so the shared rules are imported on use.
        from .walker import _interpret

        _require_declared_fields_only(self, TimeSeriesAssessment)
        profile = self.risk_change_profile
        _require_declared_fields_only(self.node_ref, NodeRef)
        _require_declared_fields_only(profile, RiskChangeProfile)
        _require_declared_fields_only(profile.node_ref, NodeRef)
        if self != _interpret(profile):
            raise ValueError("Time Series assessment does not follow from its profile and the current walker version")


__all__ = [
    "OutlierFlag",
    "RegimeChangeSignal",
    "TimeSeriesAssessment",
    "TimeSeriesCaveatCode",
    "TimeSeriesConfidence",
    "TrendAssessment",
]
