"""Saved profile verification can check gaps and statuses without an input pack."""

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import (
    get_profile_dates,
    get_risk_change_profile,
    get_risk_history,
    validate_saved_profile_history,
    validate_saved_profile_sources,
)
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import FixtureIndex, RiskSummaryFixturePack

CALENDAR = tuple(date(2026, 1, 5) + timedelta(weeks=week, days=day) for week in range(13) for day in range(5))
LAST = CALENDAR[59]  # The first date with a full profile window.
MEASURE = MeasureType.VAR_1D_99
RATES = NodeRef(
    hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
    legal_entity_id="LE-UK-BANK",
    node_level=NodeLevel.DESK,
    node_id="DESK_RATES_MACRO",
    node_name="Rates Macro",
)
# A mild repeating pattern, then a move from 100 to 120 on the last date.
VALUES = tuple(95.0 + 7 * day % 11 for day in range(58)) + (100.0, 120.0)


def _data(case="clean", values=VALUES) -> dict:
    """One raw pack per call, so each test can alter its own observations."""
    data = {
        "service_version": "saved-profile-v1",
        "data_version": "saved-profile-data-v1",
        "calendar": [day.isoformat() for day in CALENDAR[: len(values)]],
        "snapshots": [
            {
                "snapshot_id": f"SNAP-{day}",
                "as_of_date": day.isoformat(),
                "is_degraded": False,
                "rows": [{"node_ref": RATES.model_dump(mode="json"), "measure_type": MEASURE.value, "value": value, "status": "OK"}],
            }
            for day, value in zip(CALENDAR, values)
        ],
    }
    if case == "degraded-prior":
        data["snapshots"][-2]["rows"][0]["status"] = "DEGRADED"
    elif case == "history-gap":
        for snapshot in data["snapshots"][32:35]:
            snapshot["rows"] = []
    return data


def _index(data: dict) -> FixtureIndex:
    return RiskSummaryFixturePack.model_validate(data).build_index()


def _saved(index, day=LAST):
    dates = get_profile_dates(day, fixture_index=index)
    profile = get_risk_change_profile(RATES, MEASURE, day, fixture_index=index)
    history = get_risk_history(RATES, MEASURE, dates[0], day, fixture_index=index)
    return profile, history, dates


@pytest.mark.parametrize("case, day", [("clean", CALENDAR[0]), ("clean", LAST), ("degraded-prior", LAST), ("history-gap", LAST)])
def test_stored_observations_do_not_require_any_service_or_calculation(case, day):
    profile, history, dates = _saved(_index(_data(case)), day)
    if day == CALENDAR[0]:
        assert profile.status_reasons == ("NO_PRIOR_BUSINESS_DAY:2026-01-05",)
    with (
        patch("src.modules.risk_analytics.service._resolve_fixture_index") as get_index,
        patch("src.modules.risk_analytics.service._sample_std") as std,
        patch("src.modules.risk_analytics.service.emit_operation") as emit,
    ):
        validate_saved_profile_history(profile, history, profile_dates=dates)
    for fn in (emit, std, get_index):
        fn.assert_not_called()


@pytest.mark.parametrize("cause", ["snapshot", "row", "degraded-snapshot"])
def test_absent_comparison_has_one_consistent_explanation(cause):
    data = _data()
    if cause == "snapshot":
        data["snapshots"].pop(-2)
    else:
        data["snapshots"][-2].update(rows=[], is_degraded=cause == "degraded-snapshot")
    profile, history, dates = _saved(_index(data))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    for reasons in [
        ("COMPARE_POINT_DEGRADED:2026-03-26", "COMPARE_SNAPSHOT_NOT_FOUND:2026-03-26"),
        ("COMPARE_SNAPSHOT_NOT_FOUND:2026-03-26", "COMPARE_NODE_MEASURE_NOT_FOUND:2026-03-26"),
        ("COMPARE_NODE_MEASURE_NOT_FOUND:2026-03-25",),
        (),
    ]:
        altered = profile.model_copy(update={"status_reasons": (*reasons, "MISSING_HISTORY_DATES:2026-03-26")})
        with pytest.raises(ValueError, match="reasons"):
            validate_saved_profile_history(altered, history, profile_dates=dates)


def test_a_coverage_gap_cannot_disappear_by_shortening_the_calendar():
    profile, history, dates = _saved(_index(_data("history-gap")))
    with pytest.raises(ValueError, match="dated reasons"):
        validate_saved_profile_history(profile, history, profile_dates=dates[:33] + dates[34:])
    clean, full, _ = _saved(_index(_data()))
    bogus = full.model_copy(update={"status_reasons": ("DEGRADED_DATES:2026-03-26",)})
    with pytest.raises(ValueError, match="dated reasons"):
        validate_saved_profile_history(clean, bogus, profile_dates=dates)


def test_mixed_missing_and_degraded_dates_preserve_order():
    data = _data("history-gap")
    data["snapshots"][-1]["is_degraded"] = True
    data["snapshots"][-2]["is_degraded"] = True
    profile, history, dates = _saved(_index(data))
    assert profile.history_points_used == 55
    assert len(history.status_reasons) == 2 and len(profile.status_reasons) == 4
    validate_saved_profile_history(profile, history, profile_dates=dates)
    for which in (profile, history):
        altered = which.model_copy(update={"status_reasons": tuple(reversed(which.status_reasons))})
        with pytest.raises(ValueError, match="reasons"):
            validate_saved_profile_history(altered if which is profile else profile, altered if which is history else history, profile_dates=dates)


@pytest.mark.parametrize(
    "change",
    [
        {"rolling_mean": None},
        {"rolling_mean": 121},
        {"rolling_min": 10},
        {"rolling_max": 121},
        {"rolling_std": -1},
        {"rolling_std": None},
        {"rolling_std": 0},
        {"delta_abs": 20.00000000001},
        {"delta_pct": 0.20000000001},
        {"volatility_change_flag": "INSUFFICIENT_HISTORY"},
        {"volatility_regime": "INSUFFICIENT_HISTORY"},
    ],
)
def test_saved_baseline_and_deltas_must_match_the_observations(change):
    profile, history, dates = _saved(_index(_data()))
    # Standalone profiles allow rounding and defaults. A saved run must be exact.
    altered = type(profile).model_validate({**profile.model_dump(), **change})
    with pytest.raises(ValueError):
        validate_saved_profile_history(altered, history, profile_dates=dates)


def test_a_valid_point_outside_recorded_extrema_is_contradictory():
    profile, history, dates = _saved(_index(_data()))
    first = history.points[0].model_copy(update={"value": 50_000_000.0})
    bad = history.model_copy(update={"points": (first, *history.points[1:])})
    with pytest.raises(ValueError, match="bounds"):
        validate_saved_profile_history(profile, bad, profile_dates=dates)


@pytest.mark.parametrize("count", [0, 1, 2])
def test_rolling_fields_match_valid_point_count(count):
    data = _data()
    for day in data["snapshots"][:count]:
        day["rows"][0]["value"] = 100
    for day in data["snapshots"][count:]:
        day["is_degraded"] = True
        day["rows"][0]["value"] = 900
    profile, history, dates = _saved(_index(data))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    assert profile.history_points_used == count
    for key in ("rolling_mean", "rolling_min", "rolling_max", "rolling_std"):
        bad = profile.model_copy(update={key: 1.0})
        with pytest.raises(ValueError, match="rolling"):
            validate_saved_profile_history(bad, history, profile_dates=dates)


@pytest.mark.parametrize("units", [5, 6])
def test_nonconstant_subnormal_values_can_have_a_zero_deviation(units):
    data = _data()
    for day in data["snapshots"]:
        day["rows"][0]["value"] = 2 * 5e-324
    data["snapshots"][0]["rows"][0]["value"] = 0
    data["snapshots"][-1]["rows"][0]["value"] = units * 5e-324
    profile, history, dates = _saved(_index(data))
    assert (profile.rolling_std == 0) == (units == 5)
    validate_saved_profile_history(profile, history, profile_dates=dates)
    if units == 6:
        with pytest.raises(ValueError, match="deviation"):
            validate_saved_profile_history(profile.model_copy(update={"rolling_std": 0}), history, profile_dates=dates)


def test_short_window_minimum_counts_dates_including_gaps():
    data = _data()
    for day in data["snapshots"][-10:-4]:
        day["rows"] = []
    profile, history, dates = _saved(_index(data))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    assert profile.volatility_change_flag == "INSUFFICIENT_HISTORY"
    altered = profile.model_copy(update={"volatility_change_flag": "STABLE"})
    with pytest.raises(ValueError, match="availability"):
        validate_saved_profile_history(altered, history, profile_dates=dates)


def test_shared_sources_require_consistent_dates_and_ids_even_with_different_gaps():
    profile, history, _ = _saved(_index(_data()))
    gap_profile, gap_history, _ = _saved(_index(_data("history-gap")))
    validate_saved_profile_sources(())
    validate_saved_profile_sources(((profile, history), (gap_profile, gap_history)))
    for index, new_id in [(1, "foreign"), (33, history.points[0].snapshot_id)]:
        # Day 33 is absent from the first history. Only a reverse ID lookup can
        # identify a conflict with that history when the second scope supplies it.
        data = _data()
        data["snapshots"].pop(0)
        data["snapshots"][index - 1]["snapshot_id"] = new_id
        other, altered, dates = _saved(_index(data))
        validate_saved_profile_history(other, altered, profile_dates=dates)
        gap_pair, conflict = (gap_profile, gap_history), (other, altered)
        for pairs in ((gap_pair, conflict), (conflict, gap_pair)):
            with pytest.raises(ValueError, match="snapshot ID and date"):
                validate_saved_profile_sources(pairs)


def test_missing_snapshot_cannot_coexist_with_a_missing_row_or_an_observed_value():
    data = _data()
    full = _saved(_index(_data()))[:2]
    data["snapshots"][-2]["rows"] = []
    missing_row = _saved(_index(data))[:2]
    data["snapshots"].pop(-2)
    missing_snapshot = _saved(_index(data))[:2]
    validate_saved_profile_sources((missing_row, full))
    for present in (full, missing_row):
        for pairs in ((present, missing_snapshot), (missing_snapshot, present)):
            with pytest.raises(ValueError, match="snapshot"):
                validate_saved_profile_sources(pairs)


def test_missing_row_reveals_the_quality_of_the_shared_snapshot():
    def source(*, degraded=False, omit=False, row_degraded=False):
        data = _data()
        prior = data["snapshots"][-2]
        prior["is_degraded"] = degraded
        if omit:
            prior["rows"].clear()
        elif row_degraded:
            prior["rows"][0]["status"] = "DEGRADED"
        profile, history, dates = _saved(_index(data))
        validate_saved_profile_history(profile, history, profile_dates=dates)
        return profile, history

    good = source()
    bad_row = source(row_degraded=True)
    missing_good = source(omit=True)
    missing_bad = source(omit=True, degraded=True)
    # A degraded observation alone does not prove that the entire snapshot was degraded.
    validate_saved_profile_sources((good, bad_row, missing_good))
    validate_saved_profile_sources((missing_bad, source(degraded=True)))
    for incompatible in (good, missing_good):
        for pairs in ((incompatible, missing_bad), (missing_bad, incompatible)):
            with pytest.raises(ValueError, match="snapshot"):
                validate_saved_profile_sources(pairs)
