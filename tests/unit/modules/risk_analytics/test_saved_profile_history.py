"""Saved profile verification can check gaps and statuses without an input pack."""

import inspect
import statistics
from datetime import date, datetime, timedelta, timezone
from math import inf, nan
from unittest.mock import patch

import pytest

from src.modules import risk_analytics
from src.modules.risk_analytics import (
    get_profile_dates,
    get_risk_change_profile,
    get_risk_history,
    get_risk_summary,
    validate_saved_profile_history,
    validate_saved_profile_sources,
)
from src.modules.risk_analytics.contracts import (
    HierarchyScope,
    MeasureType,
    NodeLevel,
    NodeRef,
    RiskHistorySeries,
    SummaryStatus,
)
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


def _saved(index, day=LAST, operation=get_risk_change_profile):
    dates = get_profile_dates(day, fixture_index=index)
    profile = operation(RATES, MEASURE, day, fixture_index=index)
    history = get_risk_history(RATES, MEASURE, dates[0], day, fixture_index=index)
    return profile, history, dates


@pytest.mark.parametrize("case, day", [("clean", CALENDAR[0]), ("clean", LAST), ("degraded-prior", LAST), ("history-gap", LAST)])
def test_stored_observations_do_not_require_any_service_or_calculation(case, day):
    profile, history, dates = _saved(_index(_data(case)), day)
    if day == CALENDAR[0]:
        assert profile.status_reasons == ("NO_PRIOR_BUSINESS_DAY:2026-01-05",)
    with (
        patch("src.modules.risk_analytics.service._resolve_fixture_index") as get_index,
        patch("src.modules.risk_analytics.service._default_fixture_index") as default_index,
        patch("src.modules.risk_analytics.service._sample_std") as std,
        patch("src.modules.risk_analytics.service.emit_operation") as emit,
    ):
        validate_saved_profile_history(profile, history, profile_dates=dates)
        validate_saved_profile_sources(((profile, history),))
    for fn in (emit, std, get_index, default_index):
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
        ("COMPARE_POINT_DEGRADED:2026-03-26",),
        ("COMPARE_NODE_MEASURE_NOT_FOUND:2026-03-26", "COMPARE_POINT_DEGRADED:2026-03-26"),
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


@pytest.mark.parametrize(("deciding", "available"), [(50, True), (49, False)], ids=["tenth-last", "eleventh-last"])
def test_short_window_holds_exactly_ten_dates(deciding, available):
    data = _data()
    # Four of the last nine dates are clean, so the deciding date supplies the fifth or falls outside.
    kept = {*range(30), deciding, *range(56, 60)}
    for position, snapshot in enumerate(data["snapshots"]):
        snapshot["is_degraded"] = position not in kept
    profile, history, dates = _saved(_index(data))
    assert (profile.volatility_change_flag != "INSUFFICIENT_HISTORY") == available
    validate_saved_profile_history(profile, history, profile_dates=dates)
    flipped = profile.model_copy(update={"volatility_change_flag": "INSUFFICIENT_HISTORY" if available else "STABLE"})
    with pytest.raises(ValueError, match="availability"):
        validate_saved_profile_history(flipped, history, profile_dates=dates)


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
    data["snapshots"][-2]["is_degraded"] = True
    missing_row_degraded_snapshot = _saved(_index(data))[:2]
    data["snapshots"].pop(-2)
    missing_snapshot = _saved(_index(data))[:2]
    validate_saved_profile_sources((missing_row, full))
    for present in (full, missing_row, missing_row_degraded_snapshot):
        for pairs in ((present, missing_snapshot), (missing_snapshot, present)):
            with pytest.raises(ValueError, match="missing comparison snapshot"):
                validate_saved_profile_sources(pairs)


def test_missing_snapshot_cannot_coexist_with_a_degraded_point():
    # A degraded point does not show the snapshot quality, but it does show that the snapshot exists.
    present = _saved(_index(_data("degraded-prior")))[:2]
    data = _data()
    data["snapshots"].pop(-2)
    absent = _saved(_index(data))[:2]
    for pairs in ((present, absent), (absent, present)):
        with pytest.raises(ValueError, match="missing comparison snapshot"):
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


def test_public_names_and_signatures():
    added = {
        "PROFILE_WINDOW_DAYS": None,
        "get_profile_dates": ["as_of_date", "*fixture_index"],
        "validate_profile_history": ["summary", "history", "*fixture_index"],
        "validate_saved_profile_history": ["summary", "history", "*profile_dates"],
        "validate_saved_profile_sources": ["evidence"],
    }
    existing = {"RiskChangeProfile", "get_risk_change_profile", "get_risk_delta", "get_risk_history", "get_risk_summary"}
    assert set(risk_analytics.__all__) == existing | set(added)
    assert not [name for name in dir(risk_analytics) if "attribution" in name.lower()]
    assert risk_analytics.PROFILE_WINDOW_DAYS == 60
    for name, expected in added.items():
        if expected is not None:
            parameters = inspect.signature(getattr(risk_analytics, name)).parameters.values()
            assert [("*" if p.kind is p.KEYWORD_ONLY else "") + p.name for p in parameters] == expected


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
@pytest.mark.parametrize("defect", ["clean", "degraded-row", "degraded-snapshot", "missing-row", "missing-snapshot"])
@pytest.mark.parametrize("anchor", [0, 3, 59, 64])
def test_every_default_result_passes_before_and_after_reload(operation, defect, anchor):
    data = _data(values=(*VALUES[:5], *VALUES))
    # The anchor observation must exist, so gaps fall just before it, or after the first date.
    at = max(1, anchor - 1) if "missing" in defect else anchor
    affected = data["snapshots"][at]
    if defect == "degraded-row":
        affected["rows"][0]["status"] = "DEGRADED"
    elif defect == "degraded-snapshot":
        affected["is_degraded"] = True
    elif defect == "missing-row":
        affected["rows"] = []
    elif defect == "missing-snapshot":
        data["snapshots"].remove(affected)
    result, history, dates = _saved(_index(data), CALENDAR[anchor], operation)
    before = result.model_dump(), history.model_dump()
    reloaded = type(result).model_validate_json(result.model_dump_json()), RiskHistorySeries.model_validate_json(history.model_dump_json())
    with patch("src.modules.risk_analytics.service.emit_operation") as emit:
        for pair in ((result, history), reloaded):
            assert validate_saved_profile_history(*pair, profile_dates=dates) is None
            assert validate_saved_profile_sources((pair,)) is None
    emit.assert_not_called()
    assert (result.model_dump(), history.model_dump()) == before


def test_signed_zeros_are_equal():
    profile, history, dates = _saved(_index(_data(values=(0.0,) * 60)))
    zeros = ("current_value", "previous_value", "delta_abs", "rolling_mean", "rolling_std", "rolling_min", "rolling_max")
    validate_saved_profile_history(profile.model_copy(update=dict.fromkeys(zeros, -0.0)), history, profile_dates=dates)


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
def test_saved_check_covers_the_default_request_only(operation):
    clean = _index(_data())
    _, history, dates = _saved(clean, operation=operation)
    other_day = operation(RATES, MEASURE, LAST, compare_to_date=dates[-3], fixture_index=clean)
    with pytest.raises(ValueError, match="comparison"):
        validate_saved_profile_history(other_day, history, profile_dates=dates)

    gap = _index(_data("history-gap"))
    result, history, dates = _saved(gap, operation=operation)
    strict = operation(RATES, MEASURE, LAST, require_complete=True, fixture_index=gap)
    with pytest.raises(ValueError, match="summary reasons"):
        validate_saved_profile_history(strict, history, profile_dates=dates)
    strict_history = get_risk_history(RATES, MEASURE, dates[0], LAST, require_complete=True, fixture_index=gap)
    with pytest.raises(ValueError, match="history status"):
        validate_saved_profile_history(result, strict_history, profile_dates=dates)


def test_profile_dates_must_be_an_ordered_window_ending_on_the_anchor():
    profile, history, dates = _saved(_index(_data()), CALENDAR[9])
    for bad in (
        (),
        (dates[0], dates[2], dates[1], *dates[3:]),
        (dates[0], dates[1], dates[1], *dates[2:]),
        dates[:-1],
        (*dates, CALENDAR[10]),
    ):
        with pytest.raises(ValueError, match="profile window"):
            validate_saved_profile_history(profile, history, profile_dates=bad)


def test_profile_dates_must_end_on_the_summary_date():
    index = _index(_data())
    _, earlier_history, earlier_dates = _saved(index, CALENDAR[8])
    profile, _, _ = _saved(index, CALENDAR[9])
    with pytest.raises(ValueError, match="profile window"):
        validate_saved_profile_history(profile, earlier_history, profile_dates=earlier_dates)


def test_profile_dates_cannot_exceed_the_window():
    # Equal values keep every other recorded fact true for either window length.
    index = _index(_data(values=(100.0,) * 61))
    profile, history, dates = _saved(index, CALENDAR[60])
    validate_saved_profile_history(profile, history, profile_dates=dates)
    longer = get_risk_history(RATES, MEASURE, CALENDAR[0], CALENDAR[60], fixture_index=index)
    counted = profile.model_copy(update={"history_points_used": 61})
    with pytest.raises(ValueError, match="profile window"):
        validate_saved_profile_history(counted, longer, profile_dates=CALENDAR[:61])


OTHER_NODE = RATES.model_copy(update={"node_id": "DESK_OTHER"})
RENAMED = RATES.model_copy(update={"node_name": "Renamed"})


@pytest.mark.parametrize(
    "change",
    [
        {"start_date": CALENDAR[1]},
        {"end_date": CALENDAR[60]},
        {"node_ref": OTHER_NODE},
        {"node_ref": RENAMED},
        {"measure_type": MeasureType.ES_97_5},
        {"service_version": "other"},
    ],
)
def test_history_must_share_the_window_and_identity_of_the_summary(change):
    profile, history, dates = _saved(_index(_data()))
    with pytest.raises(ValueError, match="window or scope"):
        validate_saved_profile_history(profile, history.model_copy(update=change), profile_dates=dates)


@pytest.mark.parametrize("change", [{"node_ref": OTHER_NODE}, {"node_ref": RENAMED}, {"measure_type": MeasureType.ES_97_5}])
def test_every_point_must_share_the_identity_of_the_summary(change):
    profile, history, dates = _saved(_index(_data()))
    first, *rest = history.points
    altered = history.model_copy(update={"points": (first.model_copy(update=change), *rest)})
    with pytest.raises(ValueError, match="inconsistent dates, sources or observations"):
        validate_saved_profile_history(profile, altered, profile_dates=dates)


def test_generated_at_is_the_deterministic_time():
    profile, history, dates = _saved(_index(_data()))
    expected = datetime(LAST.year, LAST.month, LAST.day, 18, tzinfo=timezone.utc)
    assert profile.generated_at == expected
    for wrong in (expected + timedelta(microseconds=1), expected - timedelta(days=1), expected.replace(tzinfo=None)):
        with pytest.raises(ValueError, match="window or scope"):
            validate_saved_profile_history(profile.model_copy(update={"generated_at": wrong}), history, profile_dates=dates)


SUMMARY_NUMBERS = (
    "current_value",
    "previous_value",
    "delta_abs",
    "delta_pct",
    "rolling_mean",
    "rolling_std",
    "rolling_min",
    "rolling_max",
    "history_points_used",
)


@pytest.mark.parametrize("bad", [nan, inf, -inf])
@pytest.mark.parametrize("field", SUMMARY_NUMBERS)
def test_summary_numbers_must_be_finite(field, bad):
    profile, history, dates = _saved(_index(_data()))
    with pytest.raises(ValueError, match="finite"):
        validate_saved_profile_history(profile.model_copy(update={field: bad}), history, profile_dates=dates)


@pytest.mark.parametrize("bad", [nan, inf, -inf, pytest.param(10**400, id="oversized")])
@pytest.mark.parametrize("status", ["OK", "DEGRADED"])
@pytest.mark.parametrize("position", [0, 30, -2, -1], ids=["first", "interior", "prior", "current"])
def test_history_values_must_be_finite(position, status, bad):
    data = _data()
    data["snapshots"][position]["rows"][0]["status"] = status
    profile, history, dates = _saved(_index(data))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    points = list(history.points)
    points[position] = points[position].model_copy(update={"value": bad})
    with pytest.raises(ValueError, match="finite"):
        validate_saved_profile_history(profile, history.model_copy(update={"points": tuple(points)}), profile_dates=dates)


@pytest.mark.parametrize(
    ("prior", "current", "delta_abs", "delta_pct"),
    [(-1e308, 1e308, inf, inf), (1e-308, 120.0, 120.0, inf)],
    ids=["absolute", "percentage"],
)
def test_an_overflowing_delta_between_finite_observations_is_rejected(prior, current, delta_abs, delta_pct):
    values = (0.0,) * 58 + (prior, current)
    index = _index(_data(values=values))
    with pytest.raises(ValueError):
        get_risk_change_profile(RATES, MEASURE, LAST, fixture_index=index)
    # Every recorded fact is what the observations give. Only finiteness fails.
    template, _, dates = _saved(_index(_data()))
    profile = template.model_copy(
        update={
            "current_value": current,
            "previous_value": prior,
            "delta_abs": delta_abs,
            "delta_pct": delta_pct,
            "rolling_mean": statistics.mean(values),
            "rolling_std": statistics.stdev(values),
            "rolling_min": min(values),
            "rolling_max": max(values),
        }
    )
    history = get_risk_history(RATES, MEASURE, dates[0], LAST, fixture_index=index)
    with pytest.raises(ValueError, match="finite"):
        validate_saved_profile_history(profile, history, profile_dates=dates)


def test_points_must_be_an_ordered_subset_with_unique_sources():
    data = _data()
    data["snapshots"][3]["rows"] = []
    profile, history, dates = _saved(_index(data), CALENDAR[9])
    first, second, third, *rest = history.points
    weekend = first.model_copy(update={"date": date(2026, 1, 10), "snapshot_id": "WEEKEND"})
    for points in (
        (first, first, second, third, *rest),
        (second, first, third, *rest),
        (*history.points[:4], weekend, *history.points[4:]),
        (first, second.model_copy(update={"snapshot_id": first.snapshot_id}), third, *rest),
        (first.model_copy(update={"status": SummaryStatus.PARTIAL}), second, third, *rest),
    ):
        with pytest.raises(ValueError, match="inconsistent dates, sources or observations"):
            validate_saved_profile_history(profile, history.model_copy(update={"points": points}), profile_dates=dates)


def test_the_anchor_point_must_exist_and_match():
    profile, history, dates = _saved(_index(_data()))
    with pytest.raises(ValueError, match="current observation"):
        validate_saved_profile_history(profile, history.model_copy(update={"points": history.points[:-1]}), profile_dates=dates)
    for change in ({"current_value": 120.00000000000001}, {"snapshot_id": "foreign"}):
        with pytest.raises(ValueError, match="current observation"):
            validate_saved_profile_history(profile.model_copy(update=change), history, profile_dates=dates)


def test_the_comparison_is_the_previous_window_date_even_when_degraded():
    for case in ("clean", "degraded-prior"):
        profile, history, dates = _saved(_index(_data(case)))
        assert profile.previous_value == history.points[-2].value == 100
        for change in (
            {"compare_to_date": dates[-3]},
            {"compare_to_date": None},
            {"previous_value": history.points[-3].value},
            {"previous_value": None, "delta_abs": None, "delta_pct": None},
        ):
            with pytest.raises(ValueError, match="comparison observation"):
                validate_saved_profile_history(profile.model_copy(update=change), history, profile_dates=dates)


def test_a_missing_or_impossible_comparison_stays_null():
    data = _data()
    data["snapshots"][-2]["rows"] = []
    for day in (LAST, CALENDAR[0]):
        profile, history, dates = _saved(_index(data), day)
        assert profile.previous_value is None
        with pytest.raises(ValueError, match="comparison observation"):
            validate_saved_profile_history(profile.model_copy(update={"previous_value": 100.0}), history, profile_dates=dates)
        for field in ("delta_abs", "delta_pct"):
            with pytest.raises(ValueError, match="deltas"):
                validate_saved_profile_history(profile.model_copy(update={field: 0.0}), history, profile_dates=dates)


def test_a_zero_prior_has_no_percentage_change():
    profile, history, dates = _saved(_index(_data(values=(*VALUES[:-2], 0.0, 120.0))))
    assert (profile.delta_abs, profile.delta_pct) == (120, None)
    validate_saved_profile_history(profile, history, profile_dates=dates)
    with pytest.raises(ValueError, match="deltas"):
        validate_saved_profile_history(profile.model_copy(update={"delta_pct": 0.0}), history, profile_dates=dates)


@pytest.mark.parametrize("count", [58, 60, None])
def test_count_must_equal_the_clean_observations(count):
    profile, history, dates = _saved(_index(_data("degraded-prior")))
    assert profile.history_points_used == 59
    with pytest.raises(ValueError, match="count"):
        validate_saved_profile_history(profile.model_copy(update={"history_points_used": count}), history, profile_dates=dates)


def test_constant_values_have_no_deviation():
    profile, history, dates = _saved(_index(_data(values=(100.0,) * 60)))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    with pytest.raises(ValueError, match="deviation"):
        validate_saved_profile_history(profile.model_copy(update={"rolling_std": 5e-324}), history, profile_dates=dates)


@pytest.mark.parametrize(
    ("baseline", "short", "regime_available", "change_available"),
    [(19, 10, False, False), (20, 10, True, True), (20, 5, True, True), (20, 4, True, False)],
)
def test_volatility_availability_boundaries(baseline, short, regime_available, change_available):
    data = _data()
    kept = {*range(baseline - short), *range(60 - short, 60)}
    for position, snapshot in enumerate(data["snapshots"]):
        snapshot["is_degraded"] = position not in kept
    profile, history, dates = _saved(_index(data))
    assert profile.history_points_used == baseline
    validate_saved_profile_history(profile, history, profile_dates=dates)
    for field, available, classified in (
        ("volatility_regime", regime_available, "LOW"),
        ("volatility_change_flag", change_available, "STABLE"),
    ):
        assert (getattr(profile, field) != "INSUFFICIENT_HISTORY") == available
        flipped = profile.model_copy(update={field: "INSUFFICIENT_HISTORY" if available else classified})
        with pytest.raises(ValueError, match="availability"):
            validate_saved_profile_history(flipped, history, profile_dates=dates)


@pytest.mark.parametrize(
    ("case", "day", "history_status", "summary_status"),
    [
        ("clean", LAST, "OK", "OK"),
        ("clean", CALENDAR[0], "OK", "MISSING_COMPARE"),
        ("history-gap", LAST, "PARTIAL", "DEGRADED"),
        ("degraded-prior", LAST, "DEGRADED", "DEGRADED"),
    ],
)
def test_each_status_follows_the_recorded_observations(case, day, history_status, summary_status):
    profile, history, dates = _saved(_index(_data(case)), day)
    assert (history.status, profile.status) == (history_status, summary_status)
    for wrong in set(SummaryStatus) - {history.status}:
        with pytest.raises(ValueError, match="history status"):
            validate_saved_profile_history(profile, history.model_copy(update={"status": wrong}), profile_dates=dates)
    for wrong in set(SummaryStatus) - {profile.status}:
        with pytest.raises(ValueError, match="summary status"):
            validate_saved_profile_history(profile.model_copy(update={"status": wrong}), history, profile_dates=dates)


def test_reasons_must_match_exactly():
    data = _data("history-gap")
    data["snapshots"][-1]["is_degraded"] = True
    data["snapshots"][-2]["is_degraded"] = True
    profile, history, dates = _saved(_index(data))
    assert history.status_reasons == ("DEGRADED_DATES:2026-03-26,2026-03-27", "MISSING_DATES:2026-02-18,2026-02-19,2026-02-20")
    assert profile.status_reasons == (
        "CURRENT_POINT_DEGRADED:2026-03-27",
        "COMPARE_POINT_DEGRADED:2026-03-26",
        "DEGRADED_HISTORY_DATES:2026-03-26,2026-03-27",
        "MISSING_HISTORY_DATES:2026-02-18,2026-02-19,2026-02-20",
    )

    def wrong_reasons(reasons):
        yield (*reasons, "EXTRA:2026-03-27")
        yield (*reasons, reasons[-1])
        yield tuple(reversed(reasons))
        for position, reason in enumerate(reasons):
            for replacement in ((), (reason.replace("2026-0", "2025-0", 1),), (reason.replace(":", ": "),)):
                yield (*reasons[:position], *replacement, *reasons[position + 1 :])
        yield (*reasons[:-1], reasons[-1].replace("2026-02-18,2026-02-19", "2026-02-19,2026-02-18"))

    for wrong in wrong_reasons(history.status_reasons):
        with pytest.raises(ValueError, match="dated reasons"):
            validate_saved_profile_history(profile, history.model_copy(update={"status_reasons": wrong}), profile_dates=dates)
    for wrong in wrong_reasons(profile.status_reasons):
        with pytest.raises(ValueError, match="summary reasons"):
            validate_saved_profile_history(profile.model_copy(update={"status_reasons": wrong}), history, profile_dates=dates)


@pytest.mark.parametrize("field", ["data_version", "service_version"])
def test_shared_sources_require_one_version(field):
    pair = _saved(_index(_data()))[:2]
    data = _data()
    data[field] = "other"
    profile, history, dates = _saved(_index(data))
    validate_saved_profile_history(profile, history, profile_dates=dates)
    for pairs in ((pair, (profile, history)), ((profile, history), pair)):
        with pytest.raises(ValueError, match="version"):
            validate_saved_profile_sources(pairs)


def test_shared_sources_accept_single_and_repeated_pairs():
    for case in ("clean", "history-gap", "degraded-prior"):
        pair = _saved(_index(_data(case)))[:2]
        validate_saved_profile_sources((pair,))
        validate_saved_profile_sources((pair, pair, pair))
