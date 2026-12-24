"""The demonstration must earn its labels through the normal service paths."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from scripts.daily_var_fixtures import CALENDAR, CASE_LABELS, MEASURE, RATES, build_case
from src.modules.controls_integrity import REQUIRED_CHECK_ORDER, TrustState, get_integrity_assessment
from src.modules.risk_analytics import get_risk_change_profile

_FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


@pytest.mark.parametrize("key", CASE_LABELS)
def test_replay_and_shared_calendar(key):
    case, again = build_case(key), build_case(key)
    assert case.risk.pack.model_dump_json() == again.risk.pack.model_dump_json()
    assert case.controls.pack.model_dump_json() == again.controls.pack.model_dump_json()
    assert case.risk.pack.calendar == case.controls.pack.calendar == CALENDAR
    assert len(CALENDAR) == 60 and all(day.weekday() < 5 for day in CALENDAR)
    assert CALENDAR[0] == date(2026, 1, 5)
    assert case.as_of_date == CALENDAR[-1] == date(2026, 3, 27)
    for day, risk, controls in zip(CALENDAR, case.risk.pack.snapshots, case.controls.pack.snapshots, strict=True):
        assert risk.as_of_date == controls.as_of_date == day
        assert risk.snapshot_id == controls.snapshot_id
        assert all(r.node_ref == RATES and r.measure_type == MEASURE for r in risk.rows + controls.rows)
        if key == "history-gap" and day in CALENDAR[32:35]:
            assert risk.rows == controls.rows == ()
        else:
            assert len(risk.rows) == 1
            assert tuple(c.check_type for c in controls.rows) == REQUIRED_CHECK_ORDER


@pytest.mark.parametrize("key", ["failed", "degraded-prior", "history-gap"])
def test_demo_packs_match_interchange_schemas(key):
    case = build_case(key)
    for pack, schema_file in (
        (case.risk.pack, "risk_analytics/risk_summary_fixture_pack.schema.json"),
        (case.controls.pack, "controls_integrity/normalized_controls_fixture_pack.schema.json"),
    ):
        schema = json.loads((_FIXTURES / schema_file).read_text(encoding="utf-8"))
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(pack.model_dump(mode="json"))


@pytest.mark.parametrize(
    ("case_id", "failed_id", "current", "dispersion"), [("jump", "failed", 120, "RISING"), ("flat", "flat-failed", 100, "STABLE")]
)
def test_same_observations_crossed_with_independent_controls(case_id, failed_id, current, dispersion):
    clean, failed = build_case(case_id), build_case(failed_id)
    assert clean.risk.pack == failed.risk.pack
    assert clean.controls.pack.snapshots[:-1] == failed.controls.pack.snapshots[:-1]
    scope = RATES, MEASURE, clean.as_of_date, clean.snapshot_id
    profile = get_risk_change_profile(*scope[:3], snapshot_id=scope[3], fixture_index=clean.risk)
    assert (profile.previous_value, profile.current_value, profile.history_points_used) == (100, current, 60)
    assert profile.volatility_change_flag == dispersion
    for variant, expected in [(clean, TrustState.TRUSTED), (failed, TrustState.BLOCKED)]:
        result = get_integrity_assessment(*scope, risk_fixture_index=variant.risk, controls_fixture_index=variant.controls)
        assert result.trust_state == expected
        if expected == TrustState.TRUSTED:
            assert all(c.check_state == "PASS" for c in result.check_results)
        else:
            assert result.blocking_reason_codes == ("RECONCILIATION_FAIL",)
            assert result.check_results[3].evidence_refs[0].evidence_id == "BRK-2026-03-27-DESK_RATES_MACRO"


def test_unstable_and_corrected_comparisons():
    def profile(key):
        case = build_case(key)
        return get_risk_change_profile(RATES, MEASURE, case.as_of_date, snapshot_id=case.snapshot_id, fixture_index=case.risk)

    unstable = profile("unstable")
    assert unstable.delta_pct == 0.01
    assert unstable.volatility_regime == "ELEVATED"
    original, revised = profile("degraded-prior"), profile("corrected")
    assert original.status == "DEGRADED" and original.history_points_used == 59
    assert "COMPARE_POINT_DEGRADED:2026-03-26" in original.status_reasons
    assert revised.status == "OK" and revised.previous_value == 100
    assert original.snapshot_id == revised.snapshot_id and original.data_version != revised.data_version
    assert build_case("corrected").supersedes == "degraded-prior"
    assert profile("history-gap").history_points_used == 57
    with pytest.raises(ValueError, match="Unknown"):
        build_case("typo")
