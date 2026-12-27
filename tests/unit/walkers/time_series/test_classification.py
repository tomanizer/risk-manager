"""Classification rules, delegation parity and replay for Time Series Walker v1."""

from datetime import date
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import get_risk_change_profile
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
from src.walkers.time_series import TimeSeriesAssessment, assess_time_series

SERVICE = "src.walkers.time_series.walker.get_risk_change_profile"


@pytest.fixture(scope="module")
def request_args():
    """A request against the governed fixture pack."""
    firm = NodeRef(hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.FIRM, node_id="FIRM_GRP")
    return dict(node_ref=firm, measure_type=MeasureType.VAR_1D_99, as_of_date=date(2026, 1, 8), fixture_index=build_fixture_index())


@pytest.mark.parametrize(
    ("z", "level", "outlier"),
    [
        (3.5, "EXTREME_ELEVATED_VS_BASELINE", "EXTREME_OUTLIER"),
        (3, "EXTREME_ELEVATED_VS_BASELINE", "EXTREME_OUTLIER"),
        (2.5, "ELEVATED_VS_BASELINE", "OUTLIER"),
        (2, "ELEVATED_VS_BASELINE", "OUTLIER"),
        (1.5, "ELEVATED_VS_BASELINE", "NOT_OUTLIER"),
        (1, "ELEVATED_VS_BASELINE", "NOT_OUTLIER"),
        (0.5, "NEAR_BASELINE", "NOT_OUTLIER"),
        (0, "NEAR_BASELINE", "NOT_OUTLIER"),
        (-0.5, "NEAR_BASELINE", "NOT_OUTLIER"),
        (-1, "SUPPRESSED_VS_BASELINE", "NOT_OUTLIER"),
        (-2, "SUPPRESSED_VS_BASELINE", "OUTLIER"),
        (-3, "EXTREME_SUPPRESSED_VS_BASELINE", "EXTREME_OUTLIER"),
    ],
)
def test_level_is_signed_and_outlier_is_unsigned(profile, assess, z, level, outlier):
    result = assess(rolling_mean=profile.current_value - 2 * z, rolling_std=2)
    assert (result.current_z_score, result.trend_assessment, result.outlier_flag) == (z, level, outlier)
    assert result.caveat_codes == ()


def test_score_is_not_rounded(assess):
    result = assess(current_value=110.0, rolling_mean=100.0, rolling_std=0.7)
    assert result.current_z_score == 14.285714285714286


@pytest.mark.parametrize(("mean", "std"), [(None, 1.0), (100, None), (100, 0), (100, -1)])
def test_unavailable_score(assess, mean, std):
    result = assess(rolling_mean=mean, rolling_std=std)
    assert result.current_z_score is None
    assert result.trend_assessment == result.outlier_flag == "INSUFFICIENT_HISTORY"
    assert result.caveat_codes == ("INSUFFICIENT_HISTORY_FOR_OUTLIER", "INSUFFICIENT_HISTORY_FOR_TREND") + (
        ("ZERO_VARIANCE_BASELINE",) if std == 0 else ()
    )


@pytest.mark.parametrize("regime", list(VolatilityRegime))
@pytest.mark.parametrize("direction", list(VolatilityChangeFlag))
def test_regime_signal(assess, regime, direction):
    result = assess(volatility_regime=regime, volatility_change_flag=direction)
    assert result.volatility_regime is regime and result.volatility_direction is direction
    if "INSUFFICIENT_HISTORY" in (regime, direction):
        assert result.regime_change_signal == "INSUFFICIENT_HISTORY"
        assert result.caveat_codes == ("INSUFFICIENT_HISTORY_FOR_VOLATILITY",)
    elif direction == "STABLE":
        assert result.regime_change_signal == "STABLE_REGIME"
    elif regime in ("LOW", "NORMAL"):
        assert result.regime_change_signal == "VOLATILITY_TRENDING"
    else:
        assert result.regime_change_signal == "REGIME_SHIFTING"


@pytest.mark.parametrize(
    ("status", "count", "expected"),
    [
        ("OK", None, "INSUFFICIENT"),
        ("OK", 4, "INSUFFICIENT"),
        ("OK", 5, "LOW"),
        ("OK", 19, "LOW"),
        ("OK", 20, "MEDIUM"),
        ("OK", 39, "MEDIUM"),
        ("OK", 40, "HIGH"),
        ("OK", 60, "HIGH"),
        ("DEGRADED", 4, "INSUFFICIENT"),
        ("DEGRADED", 5, "LOW"),
        ("DEGRADED", 20, "LOW"),
        ("DEGRADED", 39, "LOW"),
        ("DEGRADED", 60, "LOW"),
        ("MISSING_COMPARE", 4, "INSUFFICIENT"),
        ("MISSING_COMPARE", 19, "LOW"),
        ("MISSING_COMPARE", 20, "MEDIUM"),
        ("MISSING_COMPARE", 40, "MEDIUM"),
        ("MISSING_COMPARE", 60, "MEDIUM"),
        ("MISSING_HISTORY", 0, "INSUFFICIENT"),
        ("MISSING_HISTORY", 60, "LOW"),
    ],
)
def test_confidence_precedence(assess, status, count, expected):
    result = assess(status=status, history_points_used=count)
    assert result.confidence == expected
    assert (
        result.caveat_codes
        == {
            "OK": (),
            "MISSING_COMPARE": ("MISSING_COMPARE_POINT",),
            "MISSING_HISTORY": ("MISSING_HISTORY_WINDOW",),
            "DEGRADED": ("DEGRADED_UPSTREAM",),
        }[status]
    )


@pytest.mark.parametrize(
    ("status", "count", "expected"),
    [("OK", 39, "MEDIUM"), ("OK", 40, "LOW"), ("OK", 60, "LOW"), ("MISSING_COMPARE", 60, "MEDIUM")],
)
def test_missing_volatility_regime_prevents_only_high_confidence(assess, status, count, expected):
    result = assess(status=status, history_points_used=count, volatility_regime=VolatilityRegime.INSUFFICIENT_HISTORY)
    assert result.confidence == expected


def test_multiple_caveats_are_visible_and_sorted(assess):
    result = assess(status=SummaryStatus.DEGRADED, rolling_std=0, volatility_change_flag="INSUFFICIENT_HISTORY")
    assert result.caveat_codes == (
        "DEGRADED_UPSTREAM",
        "INSUFFICIENT_HISTORY_FOR_OUTLIER",
        "INSUFFICIENT_HISTORY_FOR_TREND",
        "INSUFFICIENT_HISTORY_FOR_VOLATILITY",
        "ZERO_VARIANCE_BASELINE",
    )


@pytest.mark.parametrize(
    ("count", "confidence", "caveats"),
    [
        (60, "HIGH", ()),
        (39, "MEDIUM", ()),
        (19, "LOW", ("INSUFFICIENT_HISTORY_FOR_VOLATILITY",)),
    ],
)
def test_history_length_from_the_service(build_index, request_for, count, confidence, caveats):
    result = assess_time_series(**request_for(build_index(100 + i % 3 for i in range(count))))
    assert result.risk_change_profile.history_points_used == count
    assert (result.confidence, result.caveat_codes) == (confidence, caveats)


def test_opposite_recent_slopes_produce_the_same_relative_level(build_index, request_for):
    path = list(range(96, 104))
    results = [assess_time_series(**request_for(build_index([100] * 50 + p + [100, 101]))) for p in (path, path[::-1])]
    assert results[0] == results[1]
    assert results[0].current_z_score == pytest.approx(1.20429832)
    assert results[0].trend_assessment == "ELEVATED_VS_BASELINE"


@pytest.mark.parametrize(
    ("override", "status", "caveats"),
    [
        ({}, "OK", ("INSUFFICIENT_HISTORY_FOR_VOLATILITY",)),
        ({"as_of_date": date(2026, 1, 12)}, "DEGRADED", ("DEGRADED_UPSTREAM", "INSUFFICIENT_HISTORY_FOR_VOLATILITY")),
        # First calendar date: there is no prior business day.
        (
            {"as_of_date": date(2026, 1, 2)},
            "MISSING_COMPARE",
            (
                "INSUFFICIENT_HISTORY_FOR_OUTLIER",
                "INSUFFICIENT_HISTORY_FOR_TREND",
                "INSUFFICIENT_HISTORY_FOR_VOLATILITY",
                "MISSING_COMPARE_POINT",
            ),
        ),
        # The prior date exists but has no observation, which is also a gap in the window.
        (
            {"node_ref": NodeRef(hierarchy_scope="TOP_OF_HOUSE", legal_entity_id=None, node_level="BOOK", node_id="BOOK_NEW_ISSUES")},
            "DEGRADED",
            (
                "DEGRADED_UPSTREAM",
                "INSUFFICIENT_HISTORY_FOR_OUTLIER",
                "INSUFFICIENT_HISTORY_FOR_TREND",
                "INSUFFICIENT_HISTORY_FOR_VOLATILITY",
            ),
        ),
    ],
)
def test_service_statuses_become_caveats_and_replay(request_args, override, status, caveats):
    request = {**request_args, **override}
    source = get_risk_change_profile(**request)
    result = assess_time_series(**request)
    assert isinstance(result, TimeSeriesAssessment)
    assert result.risk_change_profile == source
    assert source.status == status
    assert result.caveat_codes == caveats
    assert result.generated_at == source.generated_at
    assert assess_time_series(**request) == result
    assert assess_time_series(**request).model_dump_json() == result.model_dump_json()


@pytest.mark.parametrize(
    ("override", "code"),
    [
        ({"measure_type": MeasureType.VAR_10D_99}, "UNSUPPORTED_MEASURE"),
        ({"snapshot_id": "unavailable"}, "MISSING_SNAPSHOT"),
        ({"node_ref": NodeRef(hierarchy_scope="TOP_OF_HOUSE", legal_entity_id=None, node_level="BOOK", node_id="ABSENT")}, "MISSING_NODE"),
    ],
)
def test_service_errors_are_returned_unchanged(request_args, override, code):
    request = {**request_args, **override}
    error = get_risk_change_profile(**request)
    assert isinstance(error, ServiceError) and error.status_code == code
    assert assess_time_series(**request) == error
    with patch(SERVICE, autospec=True, return_value=error) as service:
        assert assess_time_series(**request) is error
    service.assert_called_once()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"lookback_window": 59}, "lookback_window must be 60"),
        ({"snapshot_id": " "}, "snapshot_id must be non-empty"),
        ({"compare_to_date": date(2026, 1, 9)}, "compare_to_date must be on or before as_of_date"),
        ({"compare_to_date": date(2026, 1, 7)}, "compare_to_date 2026-01-07 is not a business day in the supplied calendar"),
    ],
)
def test_request_validation_errors_propagate_unchanged(request_args, override, message):
    request = {**request_args, **override}
    with pytest.raises(ValueError, match=message) as expected:
        get_risk_change_profile(**request)
    with pytest.raises(ValueError) as caught:
        assess_time_series(**request)
    assert str(caught.value) == str(expected.value)
    with patch(SERVICE, autospec=True, side_effect=expected.value), pytest.raises(ValueError) as caught:
        assess_time_series(**request)
    assert caught.value is expected.value


def test_every_argument_reaches_the_single_service_call(request_args, profile):
    request = dict(request_args, compare_to_date=date(2026, 1, 5), lookback_window=61, require_complete=True, snapshot_id="requested")
    with patch(SERVICE, autospec=True, return_value=profile) as service:
        assess_time_series(**request)
    service.assert_called_once_with(**request)
