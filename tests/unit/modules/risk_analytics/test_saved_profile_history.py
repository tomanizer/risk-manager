"""Saved profile verification can check gaps and statuses without an input pack."""

from unittest.mock import patch

import pytest

from scripts.daily_var_fixtures import CALENDAR, MEASURE, RATES, build_case
from src.modules.risk_analytics import get_profile_dates, get_risk_change_profile, get_risk_history, validate_saved_profile_history
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack


def _saved(index, day=CALENDAR[-1]):
    dates = get_profile_dates(day, fixture_index=index)
    profile = get_risk_change_profile(RATES, MEASURE, day, fixture_index=index)
    history = get_risk_history(RATES, MEASURE, dates[0], day, fixture_index=index)
    return profile, history, dates


@pytest.mark.parametrize(
    "case, day", [("jump", CALENDAR[0]), ("jump", CALENDAR[-1]), ("degraded-prior", CALENDAR[-1]), ("history-gap", CALENDAR[-1])]
)
def test_stored_observations_do_not_require_any_service_or_calculation(case, day):
    profile, history, dates = _saved(build_case(case).risk, day)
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
    data = build_case().risk.pack.model_dump(mode="json")
    if cause == "snapshot":
        data["snapshots"].pop(-2)
    else:
        data["snapshots"][-2].update(rows=[], is_degraded=cause == "degraded-snapshot")
    profile, history, dates = _saved(RiskSummaryFixturePack.model_validate(data).build_index())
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
    profile, history, dates = _saved(build_case("history-gap").risk)
    with pytest.raises(ValueError, match="dated reasons"):
        validate_saved_profile_history(profile, history, profile_dates=dates[:33] + dates[34:])
    clean, full, _ = _saved(build_case().risk)
    bogus = full.model_copy(update={"status_reasons": ("DEGRADED_DATES:2026-03-26",)})
    with pytest.raises(ValueError, match="dated reasons"):
        validate_saved_profile_history(clean, bogus, profile_dates=dates)


def test_mixed_missing_and_degraded_dates_preserve_order():
    data = build_case("history-gap").risk.pack.model_dump(mode="json")
    data["snapshots"][-1]["is_degraded"] = True
    data["snapshots"][-2]["is_degraded"] = True
    profile, history, dates = _saved(RiskSummaryFixturePack.model_validate(data).build_index())
    assert profile.history_points_used == 55
    assert len(history.status_reasons) == 2 and len(profile.status_reasons) == 4
    validate_saved_profile_history(profile, history, profile_dates=dates)
    for which in (profile, history):
        altered = which.model_copy(update={"status_reasons": tuple(reversed(which.status_reasons))})
        with pytest.raises(ValueError, match="reasons"):
            validate_saved_profile_history(altered if which is profile else profile, altered if which is history else history, profile_dates=dates)
