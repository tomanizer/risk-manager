"""Public contract and invariants for Time Series Walker v1."""

import logging
from datetime import UTC, date, datetime
from enum import StrEnum
from inspect import signature
from typing import get_type_hints

import pytest
from pydantic import ValidationError

from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile
from src.modules.risk_analytics.contracts import (
    HierarchyScope,
    MeasureType,
    NodeLevel,
    NodeRef,
    SummaryStatus,
    VolatilityChangeFlag,
    VolatilityRegime,
)
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared import ServiceError
from src.shared.telemetry import LOGGER_NAME, StdlibLoggerAdapter, configure_operation_logging
from src.walkers.time_series import (
    WALKER_VERSION,
    OutlierFlag,
    RegimeChangeSignal,
    TimeSeriesAssessment,
    TimeSeriesCaveatCode,
    TimeSeriesConfidence,
    TrendAssessment,
    assess_time_series,
)


@pytest.fixture
def fields():
    profile = RiskChangeProfile(
        node_ref=NodeRef(node_id="A", node_level=NodeLevel.DESK, hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None),
        measure_type=MeasureType.VAR_1D_99,
        as_of_date=date(2026, 1, 12),
        compare_to_date=date(2026, 1, 9),
        current_value=101.0,
        previous_value=100.0,
        rolling_mean=100.0,
        rolling_std=2.0,
        history_points_used=60,
        volatility_regime=VolatilityRegime.LOW,
        volatility_change_flag=VolatilityChangeFlag.STABLE,
        snapshot_id="pinned",
        status=SummaryStatus.OK,
        data_version="data",
        service_version="service",
        generated_at=datetime(2026, 1, 12, 18, tzinfo=UTC),
    )
    return dict(
        node_ref=profile.node_ref,
        measure_type=profile.measure_type,
        as_of_date=profile.as_of_date,
        compare_to_date=profile.compare_to_date,
        trend_assessment=TrendAssessment.NEAR_BASELINE,
        outlier_flag=OutlierFlag.NOT_OUTLIER,
        volatility_regime=profile.volatility_regime,
        volatility_direction=profile.volatility_change_flag,
        regime_change_signal=RegimeChangeSignal.STABLE_REGIME,
        current_z_score=0.5,
        confidence=TimeSeriesConfidence.HIGH,
        risk_change_profile=profile,
        snapshot_id=profile.snapshot_id,
        walker_version=WALKER_VERSION,
        generated_at=profile.generated_at,
    )


def test_public_contract(fields):
    assert WALKER_VERSION == "time_series-v1.0.0"
    assert signature(assess_time_series).parameters == signature(get_risk_change_profile).parameters
    assert get_type_hints(assess_time_series)["return"] == TimeSeriesAssessment | ServiceError
    result = TimeSeriesAssessment(**fields)
    assert result.risk_change_profile is fields["risk_change_profile"]
    assert result.caveat_codes == ()
    assert TimeSeriesAssessment.model_validate_json(result.model_dump_json()) == result
    with pytest.raises(ValidationError, match="frozen"):
        result.confidence = TimeSeriesConfidence.LOW
    with pytest.raises(ValidationError, match="narrative"):
        TimeSeriesAssessment(**fields, narrative="unsupported")


def test_field_set_types_and_defaults():
    assert {name: info.annotation for name, info in TimeSeriesAssessment.model_fields.items()} == {
        "node_ref": NodeRef,
        "measure_type": MeasureType,
        "as_of_date": date,
        "compare_to_date": date | None,
        "trend_assessment": TrendAssessment,
        "outlier_flag": OutlierFlag,
        "volatility_regime": VolatilityRegime,
        "volatility_direction": VolatilityChangeFlag,
        "regime_change_signal": RegimeChangeSignal,
        "current_z_score": float | None,
        "confidence": TimeSeriesConfidence,
        "caveat_codes": tuple[TimeSeriesCaveatCode, ...],
        "risk_change_profile": RiskChangeProfile,
        "snapshot_id": str,
        "walker_version": str,
        "generated_at": datetime,
    }
    assert [name for name, info in TimeSeriesAssessment.model_fields.items() if not info.is_required()] == ["caveat_codes"]


def test_degraded_values_are_representable(fields):
    result = TimeSeriesAssessment(**{**fields, "current_z_score": None, "caveat_codes": ("ZERO_VARIANCE_BASELINE",)})
    assert result.current_z_score is None
    assert result.caveat_codes == (TimeSeriesCaveatCode.ZERO_VARIANCE_BASELINE,)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("trend_assessment", "RISING"),
        ("outlier_flag", "MAYBE"),
        ("regime_change_signal", "UNKNOWN"),
        ("confidence", "CERTAIN"),
        ("caveat_codes", ("UNLISTED",)),
    ],
)
def test_values_outside_vocabularies_rejected(fields, field, bad):
    with pytest.raises(ValidationError, match=field):
        TimeSeriesAssessment(**{**fields, field: bad})


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("node_ref", dict(node_id="B", node_level="DESK", hierarchy_scope="TOP_OF_HOUSE", legal_entity_id=None)),
        ("measure_type", "ES_97_5"),
        ("as_of_date", date(2026, 1, 9)),
        ("compare_to_date", None),
        ("volatility_regime", "HIGH"),
        ("volatility_direction", "RISING"),
        ("snapshot_id", "other"),
        ("generated_at", datetime(2026, 1, 12, 17, tzinfo=UTC)),
    ],
)
def test_inconsistent_evidence_rejected(fields, field, bad):
    with pytest.raises(ValidationError, match=f"{field} must mirror"):
        TimeSeriesAssessment(**{**fields, field: bad})


@pytest.mark.parametrize("bad", ["", "  "])
def test_blank_walker_version_rejected(fields, bad):
    with pytest.raises(ValidationError, match="walker_version"):
        TimeSeriesAssessment(**{**fields, "walker_version": bad})


@pytest.mark.parametrize(
    ("enum", "values"),
    [
        (
            TrendAssessment,
            "NEAR_BASELINE ELEVATED_VS_BASELINE SUPPRESSED_VS_BASELINE EXTREME_ELEVATED_VS_BASELINE EXTREME_SUPPRESSED_VS_BASELINE INSUFFICIENT_HISTORY",
        ),
        (OutlierFlag, "NOT_OUTLIER OUTLIER EXTREME_OUTLIER INSUFFICIENT_HISTORY"),
        (RegimeChangeSignal, "STABLE_REGIME VOLATILITY_TRENDING REGIME_SHIFTING INSUFFICIENT_HISTORY"),
        (TimeSeriesConfidence, "HIGH MEDIUM LOW INSUFFICIENT"),
        (
            TimeSeriesCaveatCode,
            "DEGRADED_UPSTREAM INSUFFICIENT_HISTORY_FOR_OUTLIER INSUFFICIENT_HISTORY_FOR_TREND INSUFFICIENT_HISTORY_FOR_VOLATILITY MISSING_COMPARE_POINT MISSING_HISTORY_WINDOW ZERO_VARIANCE_BASELINE",
        ),
    ],
)
def test_closed_vocabulary(enum, values):
    assert issubclass(enum, StrEnum)
    assert {name: member.value for name, member in enum.__members__.items()} == {v: v for v in values.split()}


def test_entry_point_has_no_behavior(caplog):
    """The service logs every completed call, so an empty log rules out delegation and telemetry."""
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    node = NodeRef(
        hierarchy_scope=HierarchyScope.TOP_OF_HOUSE,
        legal_entity_id=None,
        node_level=NodeLevel.FIRM,
        node_id="FIRM_GRP",
        node_name="Firm Group",
    )
    request = dict(node_ref=node, measure_type=MeasureType.VAR_1D_99, as_of_date=date(2026, 1, 2), fixture_index=build_fixture_index())

    assert isinstance(get_risk_change_profile(**request), RiskChangeProfile)
    assert caplog.records
    caplog.clear()

    with pytest.raises(NotImplementedError):
        assess_time_series(**request)
    assert not caplog.records
