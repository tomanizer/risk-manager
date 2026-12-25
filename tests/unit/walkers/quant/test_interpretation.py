"""PRD-4.2-v2 inference rules, one table per rule, through ``summarize_change``."""

import math
from datetime import date
from typing import get_type_hints
from unittest.mock import patch

import pytest

from src.modules.risk_analytics.contracts import VolatilityChangeFlag, VolatilityRegime
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared import ServiceError
from src.walkers.quant import QUANT_WALKER_VERSION, QuantInterpretation, summarize_change

SERVICE = "src.walkers.quant.walker.get_risk_change_profile"
NO_PRIOR = dict(previous_value=None)
VOLATILITY_UNKNOWN = dict(volatility_regime="INSUFFICIENT_HISTORY", volatility_change_flag="INSUFFICIENT_HISTORY")
VOLATILITY_CAVEATS = ("VOLATILITY_CHANGE_FLAG_INDETERMINATE", "VOLATILITY_REGIME_INDETERMINATE")


def labels(result):
    return result.change_kind, result.significance, result.confidence, result.caveats, result.investigation_hints


# --- Delegation ---


def test_return_annotation_is_exact():
    assert get_type_hints(summarize_change)["return"] == QuantInterpretation | ServiceError


def test_arguments_are_forwarded_and_error_is_returned_unchanged(profile):
    error = ServiceError(operation="get_risk_change_profile", status_code="MISSING_NODE")
    args = (profile.node_ref, profile.measure_type, profile.as_of_date, date(2026, 1, 5), 60, True, "S", build_fixture_index())
    with patch(SERVICE, autospec=True, return_value=error) as service:
        assert summarize_change(*args) is error
    service.assert_called_once_with(*args)


# --- Profiles returned by the service ---


@pytest.mark.parametrize(
    ("node", "legal_entity", "day", "status", "expected"),
    [
        # The first calendar date has no prior date at all.
        (
            "FIRM_GRP",
            None,
            2,
            "MISSING_COMPARE",
            ("INDETERMINATE", "INSUFFICIENT_DATA", "LOW", ("COMPARE_POINT_MISSING", *VOLATILITY_CAVEATS), ("INVESTIGATE_COMPARE_GAP",)),
        ),
        # The prior date exists but the observation does not, which is also a history gap.
        (
            "DIV_GM",
            "LE-UK-BANK",
            5,
            "DEGRADED",
            ("INDETERMINATE", "INSUFFICIENT_DATA", "MEDIUM", ("PROFILE_DEGRADED", *VOLATILITY_CAVEATS), ("INVESTIGATE_DATA_COMPLETENESS",)),
        ),
        ("DIV_CR", None, 6, "OK", ("NEUTRAL", "LOW", "MEDIUM", VOLATILITY_CAVEATS, ())),
        ("FIRM_GRP", None, 8, "OK", ("FIRST_ORDER_DRIVEN", "MODERATE", "MEDIUM", VOLATILITY_CAVEATS, ())),
        ("DESK_CREDIT_INDEX", None, 8, "OK", ("FIRST_ORDER_DRIVEN", "HIGH", "MEDIUM", VOLATILITY_CAVEATS, ("INVESTIGATE_LARGE_FIRST_ORDER",))),
        # The prior is zero, so only the standard-deviation test can pass.
        (
            "BOOK_RATES_EM",
            None,
            9,
            "DEGRADED",
            (
                "FIRST_ORDER_DRIVEN",
                "HIGH",
                "MEDIUM",
                ("PROFILE_DEGRADED", *VOLATILITY_CAVEATS),
                ("INVESTIGATE_DATA_COMPLETENESS", "INVESTIGATE_LARGE_FIRST_ORDER"),
            ),
        ),
    ],
)
def test_governed_fixture_scenarios(node, legal_entity, day, status, expected):
    index = build_fixture_index()
    row = next(
        r
        for s in index.pack.snapshots
        for r in s.rows
        if (r.node_ref.node_id, r.node_ref.legal_entity_id, r.measure_type) == (node, legal_entity, "VAR_1D_99")
    )
    result = summarize_change(row.node_ref, row.measure_type, date(2026, 1, day), fixture_index=index)
    assert result.risk_change_profile.status == status
    assert labels(result) == expected
    assert result.walker_version == QUANT_WALKER_VERSION


@pytest.mark.parametrize(
    ("levels", "expected"),
    [
        ([99, 101] * 29 + [100, 100], ("NEUTRAL", "LOW", "HIGH", (), ())),
        # 6% on a noisy series is below one standard deviation and still material.
        ([90, 110] * 29 + [100, 106], ("FIRST_ORDER_DRIVEN", "MODERATE", "HIGH", (), ())),
        ([100] * 59 + [130], ("COMBINED", "HIGH", "HIGH", (), ("INVESTIGATE_LARGE_FIRST_ORDER", "INVESTIGATE_VOLATILITY_CHANGE"))),
        ([75, 125] * 29 + [100, 100], ("SECOND_ORDER_DRIVEN", "LOW", "HIGH", (), ("INVESTIGATE_VOLATILITY_REGIME",))),
    ],
)
def test_long_history_scenarios(build_request, levels, expected):
    assert labels(summarize_change(**build_request(levels))) == expected


# --- ChangeKind ---


@pytest.mark.parametrize("regime", list(VolatilityRegime))
@pytest.mark.parametrize("flag", list(VolatilityChangeFlag))
def test_change_kind(interpret, regime, flag):
    volatility = dict(volatility_regime=regime, volatility_change_flag=flag)
    active = regime in ("ELEVATED", "HIGH") or flag == "RISING"
    material = interpret(current_value=106, rolling_std=25, **volatility)
    immaterial = interpret(current_value=101, rolling_std=25, **volatility)
    no_prior = interpret(**NO_PRIOR, **volatility)
    assert material.change_kind == ("COMBINED" if active else "FIRST_ORDER_DRIVEN")
    assert immaterial.change_kind == ("SECOND_ORDER_DRIVEN" if active else "NEUTRAL")
    if regime == flag == "INSUFFICIENT_HISTORY":
        assert no_prior.change_kind == "INDETERMINATE"
    else:
        assert no_prior.change_kind == immaterial.change_kind


# --- SignificanceLevel ---


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # Rule 1: neither the move nor dispersion is observable, whatever the regime.
        (dict(**NO_PRIOR, rolling_std=None), "INSUFFICIENT_DATA"),
        (dict(**NO_PRIOR, rolling_std=0), "INSUFFICIENT_DATA"),
        (dict(**NO_PRIOR, rolling_std=None, volatility_regime="HIGH"), "INSUFFICIENT_DATA"),
        # Rule 1 needs both to be unobservable.
        (dict(**NO_PRIOR, rolling_std=2), "LOW"),
        (dict(**NO_PRIOR, rolling_std=2, volatility_regime="HIGH"), "LOW"),
        (dict(rolling_std=None), "LOW"),
        (dict(rolling_std=0), "LOW"),
        # Rule 2 by percentage when the standard-deviation test cannot apply.
        (dict(current_value=120, rolling_std=None), "HIGH"),
        (dict(current_value=120, rolling_std=0), "HIGH"),
        # Rule 3: only a HIGH regime promotes, and only a material move.
        (dict(current_value=106, rolling_std=25, volatility_regime="HIGH"), "HIGH"),
        (dict(current_value=104, rolling_std=25, volatility_regime="HIGH"), "LOW"),
        # Rule 4.
        (dict(current_value=106, rolling_std=25, volatility_regime="ELEVATED"), "MODERATE"),
        (dict(current_value=106, rolling_std=25, volatility_change_flag="RISING"), "MODERATE"),
        (dict(current_value=105, rolling_std=0), "MODERATE"),
        # A zero prior disables only the percentage test.
        (dict(previous_value=0, current_value=1, rolling_std=2), "LOW"),
        (dict(previous_value=0, current_value=2, rolling_std=2), "MODERATE"),
        (dict(previous_value=0, current_value=4, rolling_std=2), "HIGH"),
        (dict(previous_value=0, current_value=4, rolling_std=0), "LOW"),
    ],
)
def test_significance(interpret, changes, expected):
    result = interpret(**changes)
    assert result.significance == expected
    assert ("INVESTIGATE_LARGE_FIRST_ORDER" in result.investigation_hints) == (expected == "HIGH")


def test_percentage_examples(interpret, percentage_example):
    prior, current, recorded, expected, _ = percentage_example
    result = interpret(previous_value=prior, current_value=current, rolling_std=25)
    assert result.risk_change_profile.delta_pct == recorded
    assert result.significance == expected
    assert result.change_kind == ("NEUTRAL" if expected == "LOW" else "FIRST_ORDER_DRIVEN")


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize(
    ("move", "fraction", "expected"),
    [
        (5, 0.0499999999999995, "MODERATE"),
        (5, 0.049999999999999496, "LOW"),
        (20, 0.1999999999999995, "HIGH"),
        (20, 0.19999999999999948, "MODERATE"),
    ],
)
def test_percentage_tolerance_boundary(interpret, sign, move, fraction, expected):
    result = interpret(current_value=100 + sign * move, delta_pct=sign * fraction, rolling_std=25)
    assert result.risk_change_profile.delta_pct == sign * fraction
    assert result.significance == expected


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize(("multiple", "at", "below"), [(1, "MODERATE", "LOW"), (2, "HIGH", "MODERATE")])
def test_standard_deviation_boundary_is_exact(interpret, sign, multiple, at, below):
    # At most 2% of the prior, so only the standard-deviation test can pass.
    move = 10.0 * multiple
    levels = dict(previous_value=1000, current_value=1000 + sign * move, rolling_std=10)
    assert interpret(**levels, delta_abs=sign * move).significance == at
    assert interpret(**levels, delta_abs=sign * math.nextafter(move, 0)).significance == below


# --- ConfidenceLevel, QuantCaveatCode, InvestigationHint ---


@pytest.mark.parametrize("regime_known", [True, False])
@pytest.mark.parametrize("flag_known", [True, False])
@pytest.mark.parametrize(
    ("status", "status_caveats", "status_hints"),
    [
        ("OK", (), ()),
        ("DEGRADED", ("PROFILE_DEGRADED",), ("INVESTIGATE_DATA_COMPLETENESS",)),
        ("MISSING_COMPARE", ("COMPARE_POINT_MISSING",), ("INVESTIGATE_COMPARE_GAP",)),
        ("MISSING_HISTORY", ("HISTORY_INSUFFICIENT",), ("INVESTIGATE_DATA_COMPLETENESS",)),
    ],
)
def test_status_and_unknown_volatility(interpret, status, status_caveats, status_hints, regime_known, flag_known):
    result = interpret(
        status=status,
        volatility_regime="NORMAL" if regime_known else "INSUFFICIENT_HISTORY",
        volatility_change_flag="STABLE" if flag_known else "INSUFFICIENT_HISTORY",
    )
    if status in ("MISSING_COMPARE", "MISSING_HISTORY"):
        assert result.confidence == "LOW"
    else:
        assert result.confidence == ("HIGH" if status == "OK" and regime_known and flag_known else "MEDIUM")
    assert result.caveats == (
        *status_caveats,
        *(() if flag_known else ("VOLATILITY_CHANGE_FLAG_INDETERMINATE",)),
        *(() if regime_known else ("VOLATILITY_REGIME_INDETERMINATE",)),
    )
    assert result.investigation_hints == status_hints


@pytest.mark.parametrize("regime", list(VolatilityRegime))
@pytest.mark.parametrize("flag", list(VolatilityChangeFlag))
def test_volatility_hints(interpret, regime, flag):
    result = interpret(volatility_regime=regime, volatility_change_flag=flag)
    assert result.investigation_hints == (
        *(("INVESTIGATE_VOLATILITY_CHANGE",) if flag == "RISING" else ()),
        *(("INVESTIGATE_VOLATILITY_REGIME",) if regime in ("ELEVATED", "HIGH") else ()),
    )


def test_every_applicable_hint_in_lexicographic_order(interpret):
    result = interpret(current_value=106, rolling_std=40, status="DEGRADED", volatility_regime="HIGH", volatility_change_flag="RISING")
    assert labels(result) == (
        "COMBINED",
        "HIGH",
        "MEDIUM",
        ("PROFILE_DEGRADED",),
        ("INVESTIGATE_DATA_COMPLETENESS", "INVESTIGATE_LARGE_FIRST_ORDER", "INVESTIGATE_VOLATILITY_CHANGE", "INVESTIGATE_VOLATILITY_REGIME"),
    )


def test_missing_history_profile(interpret):
    result = interpret(status="MISSING_HISTORY", rolling_std=None, history_points_used=0, **VOLATILITY_UNKNOWN)
    assert labels(result) == ("NEUTRAL", "LOW", "LOW", ("HISTORY_INSUFFICIENT", *VOLATILITY_CAVEATS), ("INVESTIGATE_DATA_COMPLETENESS",))
