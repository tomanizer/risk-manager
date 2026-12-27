"""``QuantInterpretation.validate_for_handoff`` against the profile it carries (PRD-4.2-v2)."""

import inspect
import logging
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import RiskChangeProfile
from src.modules.risk_analytics.contracts import NodeRef, SummaryStatus
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared.telemetry import (
    EVENT_NAME,
    LOGGER_NAME,
    StdlibLoggerAdapter,
    configure_operation_logging,
    reset_operation_logging_to_defaults,
)
from src.walkers.quant import (
    QUANT_WALKER_VERSION,
    ChangeKind,
    ConfidenceLevel,
    InvestigationHint,
    QuantCaveatCode,
    QuantInterpretation,
    SignificanceLevel,
    summarize_change,
)

# A profile that requires three caveats and, separately, one that requires four hints.
THREE_CAVEATS = dict(status="DEGRADED", volatility_regime="INSUFFICIENT_HISTORY", volatility_change_flag="INSUFFICIENT_HISTORY")
FOUR_HINTS = dict(current_value=120, status="DEGRADED", volatility_regime="HIGH", volatility_change_flag="RISING")
CAVEATS = ("PROFILE_DEGRADED", "VOLATILITY_CHANGE_FLAG_INDETERMINATE", "VOLATILITY_REGIME_INDETERMINATE")
HINTS = ("INVESTIGATE_DATA_COMPLETENESS", "INVESTIGATE_LARGE_FIRST_ORDER", "INVESTIGATE_VOLATILITY_CHANGE", "INVESTIGATE_VOLATILITY_REGIME")


@pytest.fixture
def operations(caplog):
    """Return the operation names emitted so far through the shared logger."""
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    yield lambda: [r.structured_event["operation"] for r in caplog.records if r.name == LOGGER_NAME and r.getMessage() == EVENT_NAME]
    reset_operation_logging_to_defaults()


def accept(interpretation):
    """Accept an interpretation live and after a JSON reload."""
    assert interpretation.validate_for_handoff() is None
    reloaded = QuantInterpretation.model_validate_json(interpretation.model_dump_json())
    assert reloaded == interpretation
    assert reloaded.validate_for_handoff() is None


def reject_constructible(interpretation, **changes):
    """Build an inconsistent interpretation normally, then reject it."""
    altered = QuantInterpretation.model_validate({**interpretation.model_dump(), **changes})
    with pytest.raises(ValueError, match="does not follow from"):
        altered.validate_for_handoff()


def test_method_takes_no_arguments():
    assert list(inspect.signature(QuantInterpretation.validate_for_handoff).parameters) == ["self"]


def test_every_governed_fixture_interpretation_passes_live_and_reloaded():
    index = build_fixture_index()
    statuses = set()
    for snapshot in index.pack.snapshots:
        for row in snapshot.rows:
            result = summarize_change(row.node_ref, row.measure_type, snapshot.as_of_date, fixture_index=index)
            statuses.add(result.risk_change_profile.status)
            accept(result)
    assert statuses == {"OK", "DEGRADED", "MISSING_COMPARE"}


def test_long_history_passes_live_and_reloaded(build_request):
    result = summarize_change(**build_request(100 + i % 7 / 3 for i in range(60)))
    assert result.confidence == "HIGH"
    accept(result)


def test_missing_history_passes_live_and_reloaded(interpret):
    result = interpret(
        status="MISSING_HISTORY",
        rolling_mean=None,
        rolling_std=None,
        rolling_min=None,
        rolling_max=None,
        history_points_used=0,
        volatility_regime="INSUFFICIENT_HISTORY",
        volatility_change_flag="INSUFFICIENT_HISTORY",
    )
    assert (result.confidence, len(result.caveats)) == ("LOW", 3)
    accept(result)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (field, value)
        for field, enum in (("change_kind", ChangeKind), ("significance", SignificanceLevel), ("confidence", ConfidenceLevel))
        for value in enum
    ],
)
def test_changed_label_is_constructible_but_rejected(interpret, field, value):
    result = interpret(**FOUR_HINTS)
    if value == getattr(result, field):
        accept(result)
    else:
        reject_constructible(result, **{field: value})


@pytest.mark.parametrize("version", ["v2.0.1", "V2.0.0", "v1.0.0"])
def test_other_walker_version_rejected(interpret, version):
    assert interpret().walker_version == QUANT_WALKER_VERSION
    reject_constructible(interpret(), walker_version=version)


@pytest.mark.parametrize(
    ("field", "changes", "required"),
    [("caveats", THREE_CAVEATS, CAVEATS), ("investigation_hints", FOUR_HINTS, HINTS)],
)
def test_codes_must_match_completely_and_in_order(interpret, field, changes, required):
    result = interpret(**changes)
    assert getattr(result, field) == required
    accept(result)
    extra = {"caveats": "COMPARE_POINT_MISSING", "investigation_hints": "INVESTIGATE_COMPARE_GAP"}[field]
    for codes in (
        (),
        *(tuple(c for c in required if c != missing) for missing in required),
        (extra, *required),
        (*required, required[-1]),
        (required[0], *required),
        required[::-1],
        (required[1], required[0], *required[2:]),
    ):
        reject_constructible(result, **{field: codes})


@pytest.mark.parametrize(
    ("field", "code"),
    [*(("caveats", code) for code in QuantCaveatCode), *(("investigation_hints", code) for code in InvestigationHint)],
)
def test_unrequired_code_rejected(interpret, field, code):
    result = interpret()
    assert (result.caveats, result.investigation_hints) == ((), ())
    reject_constructible(result, **{field: (code,)})


def test_percentage_examples(interpret, percentage_example):
    prior, current, _, expected, across_the_cutoff = percentage_example
    result = interpret(previous_value=prior, current_value=current, rolling_std=25)
    assert result.significance == expected
    accept(result)
    reject_constructible(result, significance=across_the_cutoff)


@pytest.mark.parametrize("value", ["market move", None])
@pytest.mark.parametrize("location", ["interpretation", "profile", "profile.node_ref"])
def test_undeclared_attribute_rejected(interpret, location, value):
    result = interpret()
    profile = result.risk_change_profile
    cause = {"cause": value}
    altered = result.model_copy(
        update={
            "interpretation": cause,
            "profile": {"risk_change_profile": profile.model_copy(update=cause)},
            "profile.node_ref": {
                "risk_change_profile": profile.model_copy(update={"node_ref": profile.node_ref.model_copy(update=cause)}),
            },
        }[location]
    )
    assert altered == result, "model equality does not see the attribute"
    with pytest.raises(ValueError, match="undeclared"):
        altered.validate_for_handoff()


@pytest.mark.parametrize("location", ["interpretation", "profile", "profile.node_ref"])
def test_attribute_in_pydantic_extra_storage_rejected(interpret, location):
    node = interpret().risk_change_profile.node_ref.model_copy()
    profile = interpret().risk_change_profile.model_copy(update={"node_ref": node})
    result = interpret().model_copy(update={"risk_change_profile": profile})
    assert result.validate_for_handoff() is None
    target = {"interpretation": result, "profile": profile, "profile.node_ref": node}[location]
    object.__setattr__(target, "__pydantic_extra__", {"cause": "market move"})
    assert target.cause == "market move"
    with pytest.raises(ValueError, match="undeclared"):
        result.validate_for_handoff()


@pytest.mark.parametrize("location", ["interpretation", "profile", "profile.node_ref"])
def test_attribute_declared_by_a_subclass_rejected(interpret, location):
    class ExplainedInterpretation(QuantInterpretation):
        @property
        def cause(self) -> str:
            return "market move"

    class ExplainedProfile(RiskChangeProfile):
        cause: str = "market move"

    class ExplainedNode(NodeRef):
        cause: str = "market move"

    result = interpret()
    profile = result.risk_change_profile
    if location == "interpretation":
        altered = ExplainedInterpretation(**dict(result))
    elif location == "profile":
        altered = result.model_copy(update={"risk_change_profile": ExplainedProfile(**dict(profile))})
    else:
        node = ExplainedNode(**dict(profile.node_ref))
        altered = result.model_copy(update={"risk_change_profile": profile.model_copy(update={"node_ref": node})})
    with pytest.raises(ValueError, match="undeclared"):
        altered.validate_for_handoff()


def test_nested_models_are_only_the_profile_and_its_node():
    """A new nested model needs its own undeclared-attribute check."""
    definitions = QuantInterpretation.model_json_schema()["$defs"]
    assert {name for name, schema in definitions.items() if "properties" in schema} == {"RiskChangeProfile", "NodeRef"}


def test_consistent_rewrite_passes_because_authenticity_is_not_checked(interpret):
    """Known limit: this method cannot see a profile altered together with its interpretation."""
    degraded = interpret(status="DEGRADED", status_reasons=("DEGRADED_HISTORY_DATES:2026-01-09",))
    assert (degraded.confidence, degraded.caveats) == ("MEDIUM", ("PROFILE_DEGRADED",))
    hidden = degraded.risk_change_profile.model_copy(update={"status": SummaryStatus.OK, "status_reasons": ()})
    profile_only = degraded.model_copy(update={"risk_change_profile": hidden})
    with pytest.raises(ValueError, match="does not follow from"):
        profile_only.validate_for_handoff()
    accept(profile_only.model_copy(update={"confidence": ConfidenceLevel.HIGH, "caveats": (), "investigation_hints": ()}))


def test_check_is_silent_local_and_changes_nothing(build_request, operations):
    good = summarize_change(**build_request([100.0] * 59 + [130.0]))
    assert "get_risk_change_profile" in operations(), "the logger was capturing"
    unsorted = tuple(reversed(good.investigation_hints))
    assert unsorted != good.investigation_hints
    bad = good.model_copy(update={"investigation_hints": unsorted})
    before_events = operations()
    with (
        patch("src.walkers.quant.walker.get_risk_change_profile") as service,
        patch("src.walkers.quant.walker.summarize_change") as entry_point,
    ):
        for interpretation in (good, bad):
            fields, dump = dict(vars(interpretation)), interpretation.model_dump_json()
            if interpretation is good:
                assert interpretation.validate_for_handoff() is None
            else:
                with pytest.raises(ValueError):
                    interpretation.validate_for_handoff()
            assert interpretation.model_dump_json() == dump
            assert vars(interpretation).keys() == fields.keys()
            assert all(vars(interpretation)[name] is value for name, value in fields.items())
    service.assert_not_called()
    entry_point.assert_not_called()
    assert operations() == before_events
