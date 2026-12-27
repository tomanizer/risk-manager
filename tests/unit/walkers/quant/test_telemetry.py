"""The ``summarize_change`` operation event (PRD-4.2-v2, WI-4.2.6)."""

import logging
from datetime import date
from unittest.mock import patch

import pytest

from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared import ServiceError
from src.shared.telemetry import (
    EVENT_NAME,
    LOGGER_NAME,
    StdlibLoggerAdapter,
    configure_operation_logging,
    reset_operation_logging_to_defaults,
)
from src.walkers.quant import QuantInterpretation, summarize_change

SERVICE = "src.walkers.quant.walker.get_risk_change_profile"
FIRM = NodeRef(
    hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.FIRM, node_id="FIRM_GRP", node_name="Firm Group"
)
ABSENT = NodeRef(hierarchy_scope=HierarchyScope.LEGAL_ENTITY, legal_entity_id="LE-X", node_level=NodeLevel.BOOK, node_id="ABSENT")
NO_LABELS = (None, None, None)


@pytest.fixture(autouse=True)
def operation_logging(caplog):
    """Capture through the stdlib logger, and restore the shared defaults after each test."""
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    yield
    reset_operation_logging_to_defaults()


@pytest.fixture
def events(caplog):
    """Return the walker's records. The upstream service logs its own to the same logger."""
    return lambda: [r for r in caplog.records if getattr(r, "structured_event", {}).get("operation") == "summarize_change"]


@pytest.fixture(scope="module")
def request_args():
    """An ``OK`` request against the governed fixture pack, with no pinned snapshot."""
    return dict(node_ref=FIRM, measure_type=MeasureType.VAR_1D_99, as_of_date=date(2026, 1, 8), fixture_index=build_fixture_index())


def check_event(record, request, status, level, labels):
    """Check the level and the complete payload, so that any added or missing field fails."""
    payload = dict(record.structured_event)
    duration = payload.pop("duration_ms")
    assert isinstance(duration, int) and duration >= 0
    node = request["node_ref"]
    change_kind, significance, confidence = labels
    assert payload == {
        "operation": "summarize_change",
        "status": status,
        "node_ref": {
            "node_id": node.node_id,
            "node_level": node.node_level.value,
            "hierarchy_scope": node.hierarchy_scope.value,
            "legal_entity_id": node.legal_entity_id,
        },
        "measure_type": request["measure_type"].value,
        "as_of_date": request["as_of_date"].isoformat(),
        "snapshot_id": request.get("snapshot_id"),
        "change_kind": change_kind,
        "significance": significance,
        "confidence": confidence,
    }
    assert (record.name, record.getMessage(), record.levelno) == (LOGGER_NAME, EVENT_NAME, level)


@pytest.mark.parametrize(
    ("override", "status", "level", "labels"),
    [
        ({}, "OK", logging.INFO, ("FIRST_ORDER_DRIVEN", "MODERATE", "MEDIUM")),
        # The payload reports as_of_date, not the requested compare date.
        ({"compare_to_date": date(2026, 1, 6)}, "OK", logging.INFO, ("FIRST_ORDER_DRIVEN", "MODERATE", "MEDIUM")),
        ({"as_of_date": date(2026, 1, 2)}, "MISSING_COMPARE", logging.INFO, ("INDETERMINATE", "INSUFFICIENT_DATA", "LOW")),
        ({"as_of_date": date(2026, 1, 12)}, "DEGRADED", logging.WARNING, ("FIRST_ORDER_DRIVEN", "MODERATE", "MEDIUM")),
    ],
)
def test_interpretation_emits_one_event(events, request_args, override, status, level, labels):
    request = {**request_args, **override}
    result = summarize_change(**request)
    assert isinstance(result, QuantInterpretation) and result.risk_change_profile.status == status
    if "compare_to_date" in override:
        assert result.risk_change_profile.compare_to_date == override["compare_to_date"]
    assert result.risk_change_profile.snapshot_id, "the event reports the requested pin, not the resolved snapshot"
    (record,) = events()
    check_event(record, request, status, level, labels)


def test_requested_snapshot_is_reported(events, request_args):
    pin = summarize_change(**request_args).risk_change_profile.snapshot_id
    request = {**request_args, "snapshot_id": pin}
    assert isinstance(summarize_change(**request), QuantInterpretation)
    _, record = events()
    check_event(record, request, "OK", logging.INFO, ("FIRST_ORDER_DRIVEN", "MODERATE", "MEDIUM"))


def test_missing_history_emits_one_event(events, interpret, profile):
    """The service cannot currently return this status, so the profile is constructed."""
    interpret(status="MISSING_HISTORY", rolling_mean=None, rolling_std=None, history_points_used=0)
    request = dict(node_ref=profile.node_ref, measure_type=profile.measure_type, as_of_date=profile.as_of_date, snapshot_id=profile.snapshot_id)
    (record,) = events()
    check_event(record, request, "MISSING_HISTORY", logging.WARNING, ("NEUTRAL", "LOW", "LOW"))


@pytest.mark.parametrize(
    ("override", "status"),
    [
        ({"measure_type": MeasureType.VAR_10D_99}, "UNSUPPORTED_MEASURE"),
        ({"snapshot_id": "unavailable", "compare_to_date": date(2026, 1, 6)}, "MISSING_SNAPSHOT"),
        ({"node_ref": ABSENT}, "MISSING_NODE"),
    ],
)
def test_service_error_emits_one_event_with_explicit_none(events, request_args, override, status):
    request = {**request_args, **override}
    result = summarize_change(**request)
    assert isinstance(result, ServiceError) and result.status_code == status
    (record,) = events()
    check_event(record, request, status, logging.WARNING, NO_LABELS)


@pytest.mark.parametrize(
    ("override", "message"),
    [({"lookback_window": 59}, "lookback_window"), ({"snapshot_id": " "}, "snapshot_id"), ({"compare_to_date": date(2026, 1, 9)}, "compare_to_date")],
)
def test_invalid_request_raises_without_event(events, request_args, override, message):
    with pytest.raises(ValueError, match=message):
        summarize_change(**{**request_args, **override})
    assert events() == []
    summarize_change(**request_args)
    assert len(events()) == 1, "the logger was capturing"


def test_duration_includes_the_service_call(events, profile):
    clock = [100.0]

    def slow_service(*args, **kwargs):
        clock[0] += 0.25
        return profile

    with (
        patch("src.shared.telemetry.operation_log.perf_time") as perf_time,
        patch(SERVICE, autospec=True, side_effect=slow_service),
    ):
        perf_time.monotonic.side_effect = lambda: clock[0]
        summarize_change(profile.node_ref, profile.measure_type, profile.as_of_date)
    (record,) = events()
    assert record.structured_event["duration_ms"] == 250


def test_shared_level_and_enable_switches_apply(events, caplog, request_args):
    degraded = {**request_args, "as_of_date": date(2026, 1, 12)}
    caplog.set_level(logging.WARNING, logger=LOGGER_NAME)
    summarize_change(**request_args)
    assert events() == []
    summarize_change(**degraded)
    assert len(events()) == 1
    configure_operation_logging(enabled=False)
    summarize_change(**degraded)
    assert len(events()) == 1
