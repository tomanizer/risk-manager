"""Typed contracts for the Quant Walker v2 surface."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.modules.risk_analytics import RiskChangeProfile
from src.modules.risk_analytics.contracts import NodeRef


NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChangeKind(StrEnum):
    FIRST_ORDER_DRIVEN = "FIRST_ORDER_DRIVEN"
    SECOND_ORDER_DRIVEN = "SECOND_ORDER_DRIVEN"
    COMBINED = "COMBINED"
    NEUTRAL = "NEUTRAL"
    INDETERMINATE = "INDETERMINATE"


class SignificanceLevel(StrEnum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ConfidenceLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class QuantCaveatCode(StrEnum):
    COMPARE_POINT_MISSING = "COMPARE_POINT_MISSING"
    HISTORY_INSUFFICIENT = "HISTORY_INSUFFICIENT"
    PROFILE_DEGRADED = "PROFILE_DEGRADED"
    VOLATILITY_REGIME_INDETERMINATE = "VOLATILITY_REGIME_INDETERMINATE"
    VOLATILITY_CHANGE_FLAG_INDETERMINATE = "VOLATILITY_CHANGE_FLAG_INDETERMINATE"


class InvestigationHint(StrEnum):
    INVESTIGATE_VOLATILITY_REGIME = "INVESTIGATE_VOLATILITY_REGIME"
    INVESTIGATE_VOLATILITY_CHANGE = "INVESTIGATE_VOLATILITY_CHANGE"
    INVESTIGATE_DATA_COMPLETENESS = "INVESTIGATE_DATA_COMPLETENESS"
    INVESTIGATE_COMPARE_GAP = "INVESTIGATE_COMPARE_GAP"
    INVESTIGATE_LARGE_FIRST_ORDER = "INVESTIGATE_LARGE_FIRST_ORDER"


def _require_declared_fields_only(model: BaseModel, declared: type[BaseModel]) -> None:
    """Reject attributes that an unchecked copy or a subclass adds; model equality ignores them."""
    if type(model) is not declared or vars(model).keys() != declared.model_fields.keys() or model.model_extra:
        raise ValueError(f"{declared.__name__} must carry its declared fields and no undeclared attribute")


class QuantInterpretation(BaseModel):
    """Typed Quant Walker interpretation built over a ``RiskChangeProfile``.

    Construction checks structure only. ``validate_for_handoff`` checks that the
    interpretive fields follow from the profile.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    risk_change_profile: RiskChangeProfile
    change_kind: ChangeKind
    significance: SignificanceLevel
    confidence: ConfidenceLevel
    caveats: tuple[QuantCaveatCode, ...] = Field(default_factory=tuple)
    investigation_hints: tuple[InvestigationHint, ...] = Field(default_factory=tuple)
    walker_version: NonEmptyStr

    def validate_for_handoff(self) -> None:
        """Raise ``ValueError`` unless this interpretation is exactly what its own profile yields.

        Applies the PRD-4.2-v2 rules again to ``risk_change_profile`` and compares every field,
        including ``walker_version``. Makes no service call, emits no event and repairs nothing.
        It does not prove that the profile is authentic or correct, or why the figure moved.
        """
        # ``walker`` imports this module, so the shared rules are imported on use.
        from .walker import _interpret

        profile = self.risk_change_profile
        _require_declared_fields_only(self, QuantInterpretation)
        _require_declared_fields_only(profile, RiskChangeProfile)
        _require_declared_fields_only(profile.node_ref, NodeRef)
        if self != _interpret(profile):
            raise ValueError("Quant interpretation does not follow from its profile and the current walker version")


__all__ = [
    "ChangeKind",
    "ConfidenceLevel",
    "InvestigationHint",
    "QuantCaveatCode",
    "QuantInterpretation",
    "SignificanceLevel",
]
