"""The ``assess_time_series`` operation event (PRD-4.3, WI-4.3.4)."""

import logging
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from src.modules.risk_analytics import RiskChangeProfile
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import build_fixture_index
from src.shared import ServiceError
from src.shared.telemetry import (
    LOGGER_NAME,
    StdlibLoggerAdapter,
    configure_operation_logging,
    reset_operation_logging_to_defaults,
)
from src.walkers.time_series import TimeSeriesAssessment, assess_time_series

SERVICE = "src.walkers.time_series.walker.get_risk_change_profile"
FIRM = NodeRef(
    hierarchy_scope=HierarchyScope.TOP_OF_HOUSE, legal_entity_id=None, node_level=NodeLevel.FIRM, node_id="FIRM_GRP", node_name="Firm Group"
)
ABSENT = NodeRef(hierarchy_scope=HierarchyScope.LEGAL_ENTITY, legal_entity_id="LE-X", node_level=NodeLevel.BOOK, node_id="ABSENT")


@pytest.fixture(scope="module")
def request_args():
    """An ``OK`` request against the governed fixture pack, with no pinned snapshot."""
    return dict(node_ref=FIRM, measure_type=MeasureType.VAR_1D_99, as_of_date=date(2026, 1, 8), fixture_index=build_fixture_index())


@pytest.fixture
def events(caplog):
    """Return the records of one operation. The upstream service logs its own to the same logger."""
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    def named(operation="assess_time_series"):
        return [r for r in caplog.records if getattr(r, "structured_event", {}).get("operation") == operation]

    yield named
    reset_operation_logging_to_defaults()


def check_event(record, request, status, level):
    """Check the level and the complete payload, so that any added or missing field fails."""
    payload = dict(record.structured_event)
    duration = payload.pop("duration_ms")
    assert isinstance(duration, int) and duration >= 0
    node = request["node_ref"]
    assert payload == {
        "operation": "assess_time_series",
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
        "walker_version": "time_series-v1.0.0",
    }
    assert record.levelno == level


@pytest.mark.parametrize(
    ("override", "status", "level"),
    [
        ({}, "OK", logging.INFO),
        ({"as_of_date": date(2026, 1, 2)}, "MISSING_COMPARE", logging.INFO),
        ({"as_of_date": date(2026, 1, 12)}, "DEGRADED", logging.WARNING),
    ],
)
def test_assessment_emits_one_event(events, request_args, override, status, level):
    request = {**request_args, **override}
    result = assess_time_series(**request)
    assert isinstance(result, TimeSeriesAssessment) and result.risk_change_profile.status == status
    assert result.snapshot_id, "the event reports the requested pin, not the resolved snapshot"
    (record,) = events()
    check_event(record, request, status, level)


def test_requested_snapshot_is_reported(events, request_args):
    request = {**request_args, "snapshot_id": assess_time_series(**request_args).snapshot_id}
    assert isinstance(assess_time_series(**request), TimeSeriesAssessment)
    _, record = events()
    check_event(record, request, "OK", logging.INFO)


def test_missing_history_emits_one_event(events, assess, profile):
    """The service cannot currently return this status, so the profile is constructed."""
    assess(status="MISSING_HISTORY", rolling_mean=None, rolling_std=None, history_points_used=0)
    request = dict(node_ref=profile.node_ref, measure_type=profile.measure_type, as_of_date=profile.as_of_date, snapshot_id=profile.snapshot_id)
    (record,) = events()
    check_event(record, request, "MISSING_HISTORY", logging.WARNING)


@pytest.mark.parametrize(
    ("override", "status"),
    [
        ({"measure_type": MeasureType.VAR_10D_99}, "UNSUPPORTED_MEASURE"),
        ({"snapshot_id": "unavailable"}, "MISSING_SNAPSHOT"),
        ({"node_ref": ABSENT}, "MISSING_NODE"),
    ],
)
def test_service_error_emits_one_event(events, request_args, override, status):
    request = {**request_args, **override}
    result = assess_time_series(**request)
    assert isinstance(result, ServiceError) and result.status_code == status
    (record,) = events()
    check_event(record, request, status, logging.WARNING)


def test_invalid_request_raises_without_event(events, request_args):
    with pytest.raises(ValueError, match="lookback_window must be 60"):
        assess_time_series(**request_args, lookback_window=59)
    assert events() == []
    assess_time_series(**request_args)
    assert len(events()) == 1, "the logger was capturing"


def test_non_finite_score_raises_without_event(events, request_args, profile):
    overflow = dict(current_value=1.7e308, previous_value=None, delta_abs=None, delta_pct=None, rolling_mean=-1.6e308, rolling_std=5e307)
    evidence = RiskChangeProfile.model_validate({**profile.model_dump(), **overflow})
    with patch(SERVICE, autospec=True, return_value=evidence), pytest.raises(ValueError, match="current_z_score"):
        assess_time_series(evidence.node_ref, evidence.measure_type, evidence.as_of_date)
    assert events() == []
    assess_time_series(**request_args)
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
        assess_time_series(profile.node_ref, profile.measure_type, profile.as_of_date)
    (record,) = events()
    assert record.structured_event["duration_ms"] == 250


def test_shared_level_and_enable_switches_apply(events, caplog, request_args):
    degraded = {**request_args, "as_of_date": date(2026, 1, 12)}
    caplog.set_level(logging.WARNING, logger=LOGGER_NAME)
    assess_time_series(**request_args)
    assert events() == []
    assess_time_series(**degraded)
    assert len(events()) == 1
    configure_operation_logging(enabled=False)
    assess_time_series(**degraded)
    assert len(events()) == 1


def test_walker_package_does_not_import_agent_runtime():
    code = "import sys, src.walkers.time_series; sys.exit(any(name.split('.')[0] == 'agent_runtime' for name in sys.modules))"
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[4], check=True)
