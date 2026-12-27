"""Test-local risk history, profiles and percentage examples for the Quant Walker."""

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef, SummaryStatus
from src.modules.risk_analytics.fixtures import FixtureIndex, FixtureRow, FixtureSnapshot, RiskSummaryFixturePack
from src.walkers.quant import QuantInterpretation, summarize_change

NODE = NodeRef(hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.DESK, node_id="DESK_TEST")

# PRD-4.2-v2 "Percentage cutoffs" examples: prior, current, recorded delta_pct, significance, level across the cutoff.
PERCENTAGE_EXAMPLES = [
    (100, 106, 0.06, "MODERATE", "LOW"),
    (100.2, 105.21, 0.049999999999999906, "MODERATE", "LOW"),
    (100.2, 95.19, -0.05000000000000005, "MODERATE", "LOW"),
    (100.2, 120.24, 0.19999999999999993, "HIGH", "MODERATE"),
    (100.2, 80.16, -0.20000000000000007, "HIGH", "MODERATE"),
    (100.2, 105.2099999999, 0.04999999999900203, "LOW", "MODERATE"),
    (100.2, 95.1900000001, -0.04999999999900203, "LOW", "MODERATE"),
    (100.2, 120.2399999999, 0.1999999999990019, "MODERATE", "HIGH"),
    (100.2, 80.1600000001, -0.19999999999900203, "MODERATE", "HIGH"),
]


@pytest.fixture(params=PERCENTAGE_EXAMPLES, ids=lambda row: f"{row[0]}-to-{row[1]}")
def percentage_example(request):
    return request.param


@pytest.fixture(scope="session")
def build_request():
    """Return a builder of the request for the last of one VaR level per weekday from 2026-01-05."""

    def build(levels) -> dict:
        levels = list(levels)
        calendar = tuple(date(2026, 1, 5) + timedelta(days=7 * (i // 5) + i % 5) for i in range(len(levels)))
        index: FixtureIndex = RiskSummaryFixturePack(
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
        return dict(node_ref=NODE, measure_type=MeasureType.VAR_1D_99, as_of_date=calendar[-1], fixture_index=index)

    return build


@pytest.fixture(scope="session")
def profile(build_request) -> RiskChangeProfile:
    """A quiet 60-point ``OK`` profile from the service: no move, and no elevated or rising dispersion."""
    result = get_risk_change_profile(**build_request([99.0, 101.0] * 29 + [100.0, 100.0]))
    assert isinstance(result, RiskChangeProfile)
    assert (result.status, result.volatility_regime, result.volatility_change_flag) == ("OK", "LOW", "STABLE")
    return result


@pytest.fixture(scope="session")
def interpret(profile):
    """Return a function that runs the walker on ``profile`` with validated field changes."""

    def run(**changes) -> QuantInterpretation:
        # Unless a test supplies them, the contract derives both deltas from the changed levels.
        evidence = RiskChangeProfile.model_validate({**profile.model_dump(exclude={"delta_abs", "delta_pct"}), **changes})
        with patch("src.walkers.quant.walker.get_risk_change_profile", autospec=True, return_value=evidence) as service:
            result = summarize_change(evidence.node_ref, evidence.measure_type, evidence.as_of_date, snapshot_id=evidence.snapshot_id)
        service.assert_called_once()
        assert isinstance(result, QuantInterpretation)
        assert result.risk_change_profile is evidence
        return result

    return run
