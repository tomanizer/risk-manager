"""Replay determinism of ``summarize_change`` (PRD-4.2-v2 "Replay and evidence", WI-4.2.7).

Each test calls the public entry point twice with identical arguments and compares the results.
The expected statuses and volatility states only prove that a scenario is the one it claims to be.
The inference rules are tested in ``test_interpretation.py``.
"""

from datetime import date

import pytest

from src.modules.risk_analytics import get_risk_change_profile
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack, build_fixture_index
from src.walkers.quant import QUANT_WALKER_VERSION, QuantInterpretation, summarize_change

UNKNOWN = "INSUFFICIENT_HISTORY"


def assert_replayed(first, second):
    assert isinstance(first, QuantInterpretation)
    assert first == second
    # JSON also separates values that compare equal, such as 0.0 and -0.0.
    assert first.model_dump_json() == second.model_dump_json()
    assert first.walker_version == second.walker_version == QUANT_WALKER_VERSION
    # An order that is only stable within one process, such as set order, is not replayable.
    assert first.caveats == tuple(sorted(first.caveats))
    assert first.investigation_hints == tuple(sorted(first.investigation_hints))


@pytest.fixture(scope="module")
def requests(build_request):
    """Requests pinned to one snapshot, over fixture indexes that are built once."""
    governed = build_fixture_index()

    def governed_request(node_id, day):
        snapshot = governed.get_snapshot_by_date(date(2026, 1, day))
        row = next(r for r in snapshot.rows if (r.node_ref.node_id, r.measure_type) == (node_id, "VAR_1D_99"))
        return dict(node_ref=row.node_ref, measure_type=row.measure_type, as_of_date=snapshot.as_of_date, fixture_index=governed)

    long_history = build_request([100] * 59 + [130])
    pack = long_history["fixture_index"].pack
    # Drop six of the last ten dates, but keep the current and prior ones: 54 valid points, four of them recent.
    gapped = RiskSummaryFixturePack(**{**dict(pack), "snapshots": pack.snapshots[:50] + pack.snapshots[56:]})

    result = {
        "long-history": long_history,
        "short-history": governed_request("FIRM_GRP", 8),
        "degraded": governed_request("BOOK_RATES_EM", 9),
        "first-calendar-date": governed_request("FIRM_GRP", 2),
        "recent-gaps": {**long_history, "fixture_index": gapped.build_index()},
    }
    for request in result.values():
        request["snapshot_id"] = request["fixture_index"].get_snapshot_by_date(request["as_of_date"]).snapshot_id
    return result


@pytest.mark.parametrize(
    ("scenario", "status", "regime_unknown", "flag_unknown"),
    [
        ("long-history", "OK", False, False),
        ("short-history", "OK", True, True),
        ("degraded", "DEGRADED", True, True),
        ("first-calendar-date", "MISSING_COMPARE", True, True),
        ("recent-gaps", "DEGRADED", False, True),
    ],
)
def test_service_result_replays(requests, scenario, status, regime_unknown, flag_unknown):
    request = requests[scenario]
    first, second = (summarize_change(**request) for _ in range(2))
    assert_replayed(first, second)

    profile = first.risk_change_profile
    assert profile == get_risk_change_profile(**request)
    assert profile.status == status
    assert (profile.volatility_regime == UNKNOWN) is regime_unknown
    assert (profile.volatility_change_flag == UNKNOWN) is flag_unknown


def test_constructed_missing_history_profile_replays(interpret):
    """Not a fixture replay: the service cannot currently return ``MISSING_HISTORY``.

    ``interpret`` patches the upstream call to return a constructed profile, equal but newly built each time.
    """
    changes = dict(
        status="MISSING_HISTORY",
        history_points_used=0,
        rolling_mean=None,
        rolling_std=None,
        rolling_min=None,
        rolling_max=None,
        volatility_regime=UNKNOWN,
        volatility_change_flag=UNKNOWN,
    )
    first, second = (interpret(**changes) for _ in range(2))
    assert_replayed(first, second)
    assert first.risk_change_profile.status == "MISSING_HISTORY"
