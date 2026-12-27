"""Request checks, pinned inputs and the completion event of the v2 daily run (PRD-5.1-v2, WI-5.1.7)."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

import src.orchestrators.daily_risk_investigation as package
from scripts.daily_var_fixtures import CALENDAR, MEASURE, MISSING_BOOK, RATES, build_case
from src.modules.controls_integrity import ControlsIntegrityFixtureIndex
from src.modules.risk_analytics.contracts import MeasureType, NodeRef
from src.modules.risk_analytics.fixtures import FixtureIndex
from src.orchestrators.daily_risk_investigation import start_daily_run, v2
from src.orchestrators.daily_risk_investigation.contracts_v2 import DailyRunResultV2
from src.orchestrators.daily_risk_investigation.replay_v2 import RiskUnit, pin_inputs
from src.shared.telemetry import LOGGER_NAME, StdlibLoggerAdapter, configure_operation_logging, reset_operation_logging_to_defaults

DAY = CALENDAR[-1]
RUN_ID = "drun_" + "0123456789abcdef" * 4


@pytest.fixture(autouse=True)
def _reset_telemetry() -> Iterator[None]:
    reset_operation_logging_to_defaults()
    yield
    reset_operation_logging_to_defaults()


def _request(key: str = "jump", **changes: Any) -> dict[str, Any]:
    case = build_case(key)
    request: dict[str, Any] = {
        "as_of_date": case.as_of_date,
        "snapshot_id": case.snapshot_id,
        "candidate_targets": case.candidate_targets,
        "measure_type": MEASURE,
        "risk_fixture_index": case.risk,
        "controls_fixture_index": case.controls,
        "unit": RiskUnit.GBP_MILLIONS,
    }
    return {**request, **changes}


def _run(key: str = "jump", **changes: Any) -> DailyRunResultV2:
    return v2.start_daily_run_v2(**_request(key, **changes))


def _forbid(monkeypatch: pytest.MonkeyPatch, *names: str) -> list[MagicMock]:
    spies = [MagicMock() for _ in names]
    for name, spy in zip(names, spies, strict=True):
        monkeypatch.setattr(v2, name, spy)
    return spies


# With no index supplied, any use of a pack starts with one of the first two calls.
LOOKUPS = ("load_risk_summary_fixture_pack", "load_controls_integrity_fixture_pack", "pin_inputs", "get_risk_summary", "emit_operation")
NO_INDEXES = {"risk_fixture_index": None, "controls_fixture_index": None}


def test_signature_matches_the_prd() -> None:
    parameters = inspect.signature(v2.start_daily_run_v2, eval_str=True).parameters
    keyword, required = inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.empty
    assert [(p.name, p.annotation, p.default) for p in parameters.values()] == [
        ("as_of_date", date, required),
        ("snapshot_id", str, required),
        ("candidate_targets", tuple[NodeRef, ...], required),
        ("measure_type", MeasureType, required),
        ("risk_fixture_index", FixtureIndex | None, None),
        ("controls_fixture_index", ControlsIntegrityFixtureIndex | None, None),
        ("unit", RiskUnit, RiskUnit.FIXTURE_UNITS),
        ("supersedes_run_id", str | None, None),
    ]
    assert [p.kind == keyword for p in parameters.values()] == [False] * 4 + [True] * 4
    assert inspect.signature(v2.start_daily_run_v2, eval_str=True).return_annotation is DailyRunResultV2


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        pytest.param({"snapshot_id": ""}, "snapshot_id", id="empty-snapshot"),
        pytest.param({"snapshot_id": "  "}, "snapshot_id", id="blank-snapshot"),
        pytest.param({"snapshot_id": None}, "snapshot_id", id="null-snapshot"),
        pytest.param({"candidate_targets": ()}, "candidate_targets", id="no-targets"),
        pytest.param({"candidate_targets": [RATES]}, "candidate_targets", id="target-list"),
        pytest.param({"candidate_targets": RATES}, "candidate_targets", id="bare-target"),
        pytest.param({"candidate_targets": (RATES, RATES.model_dump())}, "candidate_targets", id="dict-target"),
        *(
            pytest.param({"candidate_targets": (RATES, RATES.model_copy(update=change))}, None, id=f"malformed-target-{label}")
            for label, change in {
                "text-level": {"node_level": "DESK"},
                "numeric-name": {"node_name": 0},
                "padded-id": {"node_id": " BAD "},
                "blank-id": {"node_id": " "},
                "no-entity": {"legal_entity_id": None},
                "extra-field": {"extra": 1},
            }.items()
        ),
        pytest.param({"as_of_date": datetime(2026, 3, 27)}, "as_of_date", id="datetime"),
        pytest.param({"as_of_date": "2026-03-27"}, "as_of_date", id="text-date"),
        pytest.param({"measure_type": "VAR_1D_99"}, "measure_type", id="text-measure"),
        pytest.param({"unit": "EUR"}, "unit", id="unknown-unit"),
        pytest.param({"unit": None}, "unit", id="null-unit"),
    ],
)
def test_invalid_requests_are_rejected_before_lookup(changes: dict[str, Any], match: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    lookups = _forbid(monkeypatch, *LOOKUPS)
    with pytest.raises(ValueError, match=match):
        _run(**{**NO_INDEXES, **changes})
    for lookup in lookups:
        lookup.assert_not_called()


def test_correction_links(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request("corrected")
    first = _run("degraded-prior")
    saved = first.model_dump_json()
    v1_request = {name: value for name, value in request.items() if name != "unit"}
    v1_id = start_daily_run(**v1_request).run_id
    runs = {link: _run("corrected", supersedes_run_id=link) for link in (None, v1_id, first.run_id)}
    assert {link: run.supersedes_run_id for link, run in runs.items()} == {link: link for link in runs}
    assert len({run.run_id for run in runs.values()}) == 3
    assert first.model_dump_json() == saved

    lookups = _forbid(monkeypatch, *LOOKUPS)
    for bad in ("", "  ", "degraded-prior", RUN_ID + "\n", "\n" + RUN_ID, RUN_ID + "0", RUN_ID[:-1], RUN_ID.replace("abc", "ABC"), RUN_ID.encode()):
        with pytest.raises(ValueError, match="supersedes_run_id"):
            _run("corrected", supersedes_run_id=bad, **NO_INDEXES)
    for lookup in lookups:
        lookup.assert_not_called()


@pytest.mark.parametrize("held_by", ["risk", "controls", "both"])
def test_snapshot_date_mismatch_in_either_pack(held_by: str, monkeypatch: pytest.MonkeyPatch) -> None:
    case = build_case()
    changes: dict[str, Any] = {}
    for name in ("risk", "controls"):
        if held_by not in (name, "both"):
            pack = getattr(case, name).pack
            changes[f"{name}_fixture_index"] = pack.model_copy(update={"snapshots": pack.snapshots[:-1]}).build_index()
    lookups = _forbid(monkeypatch, "pin_inputs", "get_risk_summary", "emit_operation")
    # Readiness would otherwise block this run, because no pack has the measure.
    with pytest.raises(ValueError, match="as_of_date"):
        _run(as_of_date=CALENDAR[-2], measure_type=MeasureType.ES_97_5, **changes)
    for lookup in lookups:
        lookup.assert_not_called()


@pytest.mark.parametrize("source", ["risk", "controls"])
def test_untyped_or_mismatched_index_is_rejected(source: str, monkeypatch: pytest.MonkeyPatch) -> None:
    case = build_case()
    other = case.controls if source == "risk" else case.risk
    lookups = _forbid(monkeypatch, *LOOKUPS)
    for index in ({}, getattr(case, source).pack, other):
        with pytest.raises(ValueError, match=f"{source}_fixture_index"):
            _run(**{f"{source}_fixture_index": index})
    index = getattr(case, source)
    for pack in (other.pack, None):
        index.pack = pack
        with pytest.raises(ValueError, match=f"{source}_fixture_index"):
            _run(**{f"{source}_fixture_index": index})
    for lookup in lookups:
        lookup.assert_not_called()


@pytest.mark.parametrize("source", ["risk", "controls"])
@pytest.mark.parametrize("fault", ["flag", "snapshots-set", "snapshots-frozenset", "rows-set", "rows-frozenset"])
def test_altered_pack_is_rejected_before_pinning(source: str, fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    index = getattr(build_case(), source)
    pack = index.pack
    last = pack.snapshots[-1]
    if fault == "flag" and source == "risk":
        last = last.model_copy(update={"is_degraded": 0})
    elif fault == "flag":
        last = last.model_copy(update={"rows": (last.rows[0].model_copy(update={"is_row_degraded": 0}), *last.rows[1:])})
    elif fault.startswith("rows"):
        last = last.model_copy(update={"rows": {"rows-set": set, "rows-frozenset": frozenset}[fault](last.rows)})
    snapshots: Any = (*pack.snapshots[:-1], last)
    if fault.startswith("snapshots"):
        snapshots = {"snapshots-set": set, "snapshots-frozenset": frozenset}[fault](snapshots)
    # The lookups built from the original pack stay in place.
    index.pack = pack.model_copy(update={"snapshots": snapshots})
    lookups = _forbid(monkeypatch, "pin_inputs", "get_risk_summary", "assess_integrity", "emit_operation")
    with pytest.raises(ValueError):
        _run(**{f"{source}_fixture_index": index})
    for lookup in lookups:
        lookup.assert_not_called()


def test_cleared_lookups_do_not_change_the_result() -> None:
    original = _run("failed")
    cleared = build_case("failed")
    for index in (cleared.risk, cleared.controls):
        for lookup in vars(index).values():
            if isinstance(lookup, (dict, set)):
                lookup.clear()
    assert _run(risk_fixture_index=cleared.risk, controls_fixture_index=cleared.controls) == original

    # A replaced observation or check in a lookup is not in the pinned pack either.
    altered = build_case("failed")
    clean = build_case("jump")
    altered.risk.rows_by_key.update({key: row.model_copy(update={"value": 1.0}) for key, row in altered.risk.rows_by_key.items()})
    altered.controls._by_key.update(clean.controls._by_key)
    assert _run(risk_fixture_index=altered.risk, controls_fixture_index=altered.controls) == original


def test_manifest_pins_the_packs_of_the_rebuilt_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    pin, control = (MagicMock(side_effect=getattr(v2, name)) for name in ("pin_inputs", "assess_integrity"))
    monkeypatch.setattr(v2, "pin_inputs", pin)
    monkeypatch.setattr(v2, "assess_integrity", control)
    case = build_case()
    _run(risk_fixture_index=case.risk, controls_fixture_index=case.controls)
    used = [control.call_args.kwargs[name] for name in ("risk_fixture_index", "controls_fixture_index")]
    assert pin.call_count == 1
    for pinned, index, supplied in zip(pin.call_args.args, used, (case.risk, case.controls), strict=True):
        assert pinned is index.pack and index is not supplied and pinned is not supplied.pack


def test_omitted_indexes_resolve_once_at_intake(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = []
    for name in ("load_risk_summary_fixture_pack", "load_controls_integrity_fixture_pack"):
        loads.append(MagicMock(side_effect=getattr(v2, name)))
        monkeypatch.setattr(v2, name, loads[-1])
    result = v2.start_daily_run_v2(date(2026, 1, 12), "SNAP-2026-01-12", (RATES, RATES), MEASURE)
    assert [load.call_count for load in loads] == [1, 1]
    assert result.unit == "FIXTURE_UNITS" and result.supersedes_run_id is None and result.assessed_count == 2
    monkeypatch.undo()
    assert result.manifest == pin_inputs(v2.load_risk_summary_fixture_pack(), v2.load_controls_integrity_fixture_pack())


@pytest.fixture
def events(caplog: pytest.LogCaptureFixture) -> Any:
    configure_operation_logging(enabled=True, logger=StdlibLoggerAdapter(LOGGER_NAME))
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    def read() -> list[tuple[int, dict[str, Any]]]:
        logged = [(record.levelno, getattr(record, "structured_event", {})) for record in caplog.records]
        return [(level, event) for level, event in logged if event.get("operation", "").startswith("daily_run")]

    return read


@pytest.mark.parametrize(
    ("key", "status", "level", "requested", "assessed"),
    [
        ("jump", "OK", logging.INFO, 1, 1),
        ("failed", "DEGRADED", logging.WARNING, 1, 1),
        ("missing-book", "DEGRADED", logging.WARNING, 2, 1),
        ("blocked", "DEGRADED", logging.WARNING, 1, 0),
    ],
)
def test_one_event_per_result(key: str, status: str, level: int, requested: int, assessed: int, events: Any) -> None:
    result = _run(key)
    ((logged_level, event),) = events()
    duration = event.pop("duration_ms")
    assert isinstance(duration, int) and duration >= 0 and logged_level == level
    assert event == {
        "operation": "daily_run_v2",
        "status": status,
        "run_id": result.run_id,
        "snapshot_id": result.snapshot_id,
        "orchestrator_version": "2.0.0",
        "quant_version": "v2.0.0",
        "time_series_version": "time_series-v1.0.0",
        "requested_count": requested,
        "assessed_count": assessed,
    }


def test_event_omits_the_trace_context(monkeypatch: pytest.MonkeyPatch) -> None:
    (emit,) = _forbid(monkeypatch, "emit_operation")
    _run()
    assert emit.call_count == 1 and emit.call_args.kwargs["include_trace_context"] is False


def test_event_versions_equal_the_manifest(events: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fields = ("orchestrator_version", "quant_version", "time_series_version")
    results = [_run("jump"), _run("failed"), _run("blocked")]
    # Distinct versions show that the event reads the manifest. No walker runs in this case.
    changed = results[-1].manifest.model_copy(update={name: f"other-{name}" for name in fields})
    monkeypatch.setattr(v2, "pin_inputs", lambda *packs: changed)
    results.append(_run("blocked"))
    logged = [tuple(event[name] for name in fields) for _, event in events()]
    assert logged == [tuple(getattr(result.manifest, name) for name in fields) for result in results]
    assert results[-1].orchestrator_version == "other-orchestrator_version"


def test_rejected_run_emits_no_event(events: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        _run(candidate_targets=())
    with pytest.raises(ValueError):
        _run(as_of_date=CALENDAR[-2])
    monkeypatch.setattr(v2, "DailyRunResultV2", MagicMock(side_effect=ValueError("no result")))
    with pytest.raises(ValueError, match="no result"):
        _run(candidate_targets=(RATES, MISSING_BOOK))
    assert events() == []


def test_v2_is_not_exported_yet() -> None:
    names = ("start_daily_run_v2", "DailyRunResultV2", "TargetResultV2", "RiskUnit")
    assert not any(name in package.__all__ or hasattr(package, name) for name in names)
