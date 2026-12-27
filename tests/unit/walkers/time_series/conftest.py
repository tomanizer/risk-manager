"""Test-local risk history and profiles for the Time Series Walker."""

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef, SummaryStatus
from src.modules.risk_analytics.fixtures import FixtureIndex, FixtureRow, FixtureSnapshot, RiskSummaryFixturePack
from src.walkers.time_series import TimeSeriesAssessment, assess_time_series

NODE = NodeRef(hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.DESK, node_id="DESK_TEST")


def _weekdays(count: int) -> tuple[date, ...]:
    first = date(2026, 1, 5)
    return tuple(first + timedelta(days=7 * (i // 5) + i % 5) for i in range(count))


@pytest.fixture(scope="session")
def build_index():
    """Return a builder for a one-node pack with one VaR level per weekday from 2026-01-05."""

    def build(levels) -> FixtureIndex:
        levels = list(levels)
        calendar = _weekdays(len(levels))
        return RiskSummaryFixturePack(
            service_version="service",
            data_version="data",
            calendar=calendar,
            snapshots=tuple(
                FixtureSnapshot(
                    snapshot_id=f"S-{day}",
                    as_of_date=day,
                    is_degraded=False,
                    rows=(FixtureRow(node_ref=NODE, measure_type=MeasureType.VAR_1D_99, value=level, status=SummaryStatus.OK),),
                )
                for day, level in zip(calendar, levels, strict=True)
            ),
        ).build_index()

    return build


@pytest.fixture(scope="session")
def request_for():
    """Return the request for the last date of an index made by ``build_index``."""

    def request(index: FixtureIndex) -> dict:
        last = index.pack.snapshots[-1]
        return dict(node_ref=NODE, measure_type=MeasureType.VAR_1D_99, as_of_date=last.as_of_date, snapshot_id=last.snapshot_id, fixture_index=index)

    return request


@pytest.fixture(scope="session")
def profile(build_index, request_for) -> RiskChangeProfile:
    """A clean 60-point ``OK`` profile returned by the service, with an extreme last level."""
    result = get_risk_change_profile(**request_for(build_index([100.0, 101.0] * 29 + [100.0, 110.0])))
    assert isinstance(result, RiskChangeProfile)
    assert (result.status, result.history_points_used) == (SummaryStatus.OK, 60)
    return result


@pytest.fixture(scope="session")
def assess(profile):
    """Return a function that runs the walker on ``profile`` with validated field changes."""

    def run(**changes) -> TimeSeriesAssessment:
        evidence = RiskChangeProfile.model_validate({**profile.model_dump(), **changes})
        with patch("src.walkers.time_series.walker.get_risk_change_profile", autospec=True, return_value=evidence) as service:
            result = assess_time_series(evidence.node_ref, evidence.measure_type, evidence.as_of_date, snapshot_id=evidence.snapshot_id)
        service.assert_called_once()
        assert isinstance(result, TimeSeriesAssessment)
        assert result.risk_change_profile is evidence
        return result

    return run
