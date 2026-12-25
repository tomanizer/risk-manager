"""``TimeSeriesAssessment.validate_for_handoff`` against the profile it carries (PRD-4.3)."""

import logging
import math
from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import RiskChangeProfile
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
from src.shared.telemetry import (
    EVENT_NAME,
    LOGGER_NAME,
    StdlibLoggerAdapter,
    configure_operation_logging,
    reset_operation_logging_to_defaults,
)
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

ZERO_VARIANCE_CODES = ("INSUFFICIENT_HISTORY_FOR_OUTLIER", "INSUFFICIENT_HISTORY_FOR_TREND", "ZERO_VARIANCE_BASELINE")
OVERFLOW = dict(current_value=1.7e308, previous_value=None, delta_abs=None, delta_pct=None, rolling_mean=-1.6e308, rolling_std=5e307)


@pytest.fixture
def operations(caplog):
    """Return the operation names emitted so far through the shared logger."""
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    yield lambda: [r.structured_event["operation"] for r in caplog.records if r.name == LOGGER_NAME and r.getMessage() == EVENT_NAME]
    reset_operation_logging_to_defaults()


def accept(assessment):
    """Accept an assessment live and after a JSON reload."""
    assert assessment.validate_for_handoff() is None
    reloaded = TimeSeriesAssessment.model_validate_json(assessment.model_dump_json())
    assert reloaded == assessment
    assert reloaded.validate_for_handoff() is None


def reject(assessment, **changes):
    """Reject an unchecked copy that carries ``changes``."""
    with pytest.raises(ValueError):
        assessment.model_copy(update=changes).validate_for_handoff()


@pytest.mark.parametrize(
    ("as_of_date", "status"),
    [(date(2026, 1, 8), "OK"), (date(2026, 1, 12), "DEGRADED"), (date(2026, 1, 2), "MISSING_COMPARE")],
)
def test_service_assessments_pass_live_and_reloaded(as_of_date, status):
    firm = NodeRef(hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.FIRM, node_id="FIRM_GRP")
    result = assess_time_series(firm, MeasureType.VAR_1D_99, as_of_date, fixture_index=build_fixture_index())
    assert result.risk_change_profile.status == status
    accept(result)


def test_long_history_passes_live_and_reloaded(build_index, request_for):
    result = assess_time_series(**request_for(build_index(100 + i % 7 / 3 for i in range(60))))
    assert result.confidence == "HIGH"
    accept(result)


def test_missing_history_passes_live_and_reloaded(assess):
    result = assess(
        status="MISSING_HISTORY",
        rolling_mean=None,
        rolling_std=None,
        rolling_min=None,
        rolling_max=None,
        history_points_used=0,
        volatility_regime="INSUFFICIENT_HISTORY",
        volatility_change_flag="INSUFFICIENT_HISTORY",
    )
    assert (result.confidence, len(result.caveat_codes)) == ("INSUFFICIENT", 4)
    accept(result)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (field, value)
        for field, enum in (
            ("trend_assessment", TrendAssessment),
            ("outlier_flag", OutlierFlag),
            ("regime_change_signal", RegimeChangeSignal),
            ("confidence", TimeSeriesConfidence),
        )
        for value in enum
    ],
)
def test_changed_label_is_constructible_but_rejected(assess, field, value):
    result = assess()
    if value == getattr(result, field):
        accept(result)
        return
    altered = TimeSeriesAssessment.model_validate({**result.model_dump(), field: value})
    with pytest.raises(ValueError, match="does not follow from"):
        altered.validate_for_handoff()


@pytest.mark.parametrize("version", ["time_series-v1.0.1", "TIME_SERIES-v1.0.0", ""])
def test_other_walker_version_rejected(assess, version):
    assert assess().walker_version == WALKER_VERSION
    reject(assess(), walker_version=version)


@pytest.mark.parametrize(
    ("field", "profile_field", "value"),
    [
        (
            "node_ref",
            "node_ref",
            NodeRef(hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.DESK, node_id="OTHER"),
        ),
        ("measure_type", "measure_type", MeasureType.ES_97_5),
        ("as_of_date", "as_of_date", date(2026, 3, 26)),
        ("compare_to_date", "compare_to_date", None),
        ("volatility_regime", "volatility_regime", VolatilityRegime.NORMAL),
        ("volatility_direction", "volatility_change_flag", VolatilityChangeFlag.FALLING),
        ("snapshot_id", "snapshot_id", "other"),
        ("generated_at", "generated_at", datetime(2026, 1, 1, tzinfo=UTC)),
    ],
)
def test_unchecked_mirrored_field_rejected(assess, field, profile_field, value):
    result = assess()
    assert getattr(result, field) != value
    reject(result, **{field: value})
    reject(result, risk_change_profile=result.risk_change_profile.model_copy(update={profile_field: value}))


def test_score_must_be_present_exactly_when_computable(assess):
    reject(assess(), current_z_score=None)
    reject(assess(rolling_std=0), current_z_score=0.0)
    reject(assess(rolling_mean=None), current_z_score=4.0)


@pytest.mark.parametrize("towards", [math.inf, -math.inf])
def test_score_is_compared_in_the_last_binary64_digit(assess, towards):
    result = assess(rolling_std=0.7)
    nearby = math.nextafter(result.current_z_score, towards)
    altered = TimeSeriesAssessment.model_validate({**result.model_dump(), "current_z_score": nearby})
    with pytest.raises(ValueError, match="does not follow from"):
        altered.validate_for_handoff()


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_non_finite_score_in_an_unchecked_copy_rejected(assess, bad):
    reject(assess(), current_z_score=bad)


def test_positive_and_negative_zero_are_equal(assess, profile):
    result = assess(rolling_mean=profile.current_value)
    assert result.current_z_score == 0
    accept(result.model_copy(update={"current_z_score": -0.0}))


@pytest.mark.parametrize(
    "codes",
    [
        *(tuple(c for c in ZERO_VARIANCE_CODES if c != missing) for missing in ZERO_VARIANCE_CODES),
        (),
        ("DEGRADED_UPSTREAM", *ZERO_VARIANCE_CODES),
        (*ZERO_VARIANCE_CODES, ZERO_VARIANCE_CODES[-1]),
        ZERO_VARIANCE_CODES[::-1],
    ],
)
def test_caveat_codes_must_match_completely_and_in_order(assess, codes):
    result = assess(rolling_std=0)
    assert result.caveat_codes == ZERO_VARIANCE_CODES
    accept(result)
    altered = TimeSeriesAssessment.model_validate({**result.model_dump(), "caveat_codes": codes})
    assert altered.caveat_codes == codes
    with pytest.raises(ValueError, match="does not follow from"):
        altered.validate_for_handoff()


@pytest.mark.parametrize("code", list(TimeSeriesCaveatCode))
def test_unrequired_caveat_code_rejected(assess, code):
    assert assess().caveat_codes == ()
    reject(assess(), caveat_codes=(code,))


@pytest.mark.parametrize("value", ["market move", None])
@pytest.mark.parametrize("location", ["assessment", "assessment.node_ref", "profile", "profile.node_ref"])
def test_undeclared_attribute_rejected(assess, location, value):
    result = assess()
    profile = result.risk_change_profile
    cause = {"cause": value}
    altered = result.model_copy(
        update={
            "assessment": cause,
            "assessment.node_ref": {"node_ref": result.node_ref.model_copy(update=cause)},
            "profile": {"risk_change_profile": profile.model_copy(update=cause)},
            "profile.node_ref": {
                "risk_change_profile": profile.model_copy(update={"node_ref": profile.node_ref.model_copy(update=cause)}),
            },
        }[location]
    )
    assert altered == result, "model equality does not see the attribute"
    with pytest.raises(ValueError, match="undeclared"):
        altered.validate_for_handoff()


def test_attribute_declared_only_by_a_subclass_rejected(assess):
    class ExplainedProfile(RiskChangeProfile):
        cause: str

    class ExplainedNode(NodeRef):
        cause: str

    result = assess()
    profile = result.risk_change_profile
    node = ExplainedNode(**result.node_ref.model_dump(), cause="market move")
    reject(result, node_ref=node)
    reject(result, risk_change_profile=ExplainedProfile(**profile.model_dump(), cause="market move"))
    explained = profile.model_copy(update={"node_ref": node})
    reject(result, node_ref=node, risk_change_profile=explained)


@pytest.mark.parametrize("location", ["node_ref", "profile"])
def test_subclass_that_adds_no_field_rejected(assess, location):
    class ExplainedNode(NodeRef):
        @property
        def cause(self) -> str:
            return "market move"

    class ExplainedProfile(RiskChangeProfile):
        @property
        def cause(self) -> str:
            return "market move"

    result = assess()
    fields = result.risk_change_profile.model_dump()
    if location == "node_ref":
        # Both models carry the same node, so they still mirror each other.
        node = ExplainedNode(**result.node_ref.model_dump())
        changes = {"node_ref": node, "risk_change_profile": RiskChangeProfile(**{**fields, "node_ref": node})}
    else:
        changes = {"risk_change_profile": ExplainedProfile(**fields)}
    altered = TimeSeriesAssessment(**{**dict(result), **changes})
    assert getattr(altered, "node_ref" if location == "node_ref" else "risk_change_profile").cause == "market move"
    with pytest.raises(ValueError, match="undeclared"):
        altered.validate_for_handoff()


def test_attribute_in_pydantic_extra_storage_rejected(assess):
    result = assess()
    profile = result.risk_change_profile.model_copy()
    object.__setattr__(profile, "__pydantic_extra__", {"cause": "market move"})
    assert profile.cause == "market move"
    with pytest.raises(ValueError, match="undeclared"):
        result.model_copy(update={"risk_change_profile": profile}).validate_for_handoff()


@pytest.mark.parametrize("sign", [1, -1])
def test_overflowing_score_raises_and_emits_no_walker_event(build_index, request_for, profile, operations, sign):
    evidence = RiskChangeProfile.model_validate(
        {
            **profile.model_dump(),
            **OVERFLOW,
            "current_value": sign * OVERFLOW["current_value"],
            "rolling_mean": sign * OVERFLOW["rolling_mean"],
        }
    )
    with patch("src.walkers.time_series.walker.get_risk_change_profile", autospec=True, return_value=evidence):
        with pytest.raises(ValueError, match="current_z_score"):
            assess_time_series(evidence.node_ref, evidence.measure_type, evidence.as_of_date)
    assert "assess_time_series" not in operations()

    assess_time_series(**request_for(build_index([100.0] * 5)))
    assert "get_risk_change_profile" in operations(), "the logger was capturing"


def test_consistent_rewrite_passes_because_authenticity_is_not_checked(assess):
    """Known limit: this method cannot see a profile altered together with its assessment."""
    degraded = assess(status="DEGRADED", status_reasons=("DEGRADED_HISTORY_DATES:2026-01-09",))
    assert (degraded.confidence, degraded.caveat_codes) == ("LOW", ("DEGRADED_UPSTREAM",))
    hidden = degraded.risk_change_profile.model_copy(update={"status": SummaryStatus.OK, "status_reasons": ()})
    reject(degraded, risk_change_profile=hidden)
    accept(assess(**hidden.model_dump()))


def test_check_is_silent_local_and_changes_nothing(assess, operations):
    good = assess()
    bad = good.model_copy(update={"caveat_codes": (TimeSeriesCaveatCode.ZERO_VARIANCE_BASELINE, TimeSeriesCaveatCode.DEGRADED_UPSTREAM)})
    before_events = operations()
    with (
        patch("src.walkers.time_series.walker.get_risk_change_profile") as service,
        patch("src.walkers.time_series.walker.assess_time_series") as entry_point,
    ):
        for assessment in (good, bad):
            fields, dump = dict(vars(assessment)), assessment.model_dump_json()
            if assessment is good:
                assert assessment.validate_for_handoff() is None
            else:
                with pytest.raises(ValueError):
                    assessment.validate_for_handoff()
            assert assessment.model_dump_json() == dump
            assert vars(assessment).keys() == fields.keys()
            assert all(vars(assessment)[name] is value for name, value in fields.items())
    service.assert_not_called()
    entry_point.assert_not_called()
    assert operations() == before_events
