"""One populated point has the same meaning across all retrieval surfaces."""

from __future__ import annotations

import json
from math import inf, nan
from sys import float_info

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from src.modules.risk_analytics import get_risk_change_profile, get_risk_delta, get_risk_history, get_risk_summary
from src.modules.risk_analytics.contracts import RiskHistoryPoint, RiskSummary, SummaryStatus
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack, resolve_default_fixture_path


def _pack() -> dict:
    data = json.loads(resolve_default_fixture_path().read_text(encoding="utf-8"))
    data["snapshots"] = data["snapshots"][:3]
    for snapshot in data["snapshots"]:
        snapshot["rows"] = [next(row for row in snapshot["rows"] if row["node_ref"]["node_id"] == "FIRM_GRP" and row["measure_type"] == "VAR_1D_99")]
    return data


def _schema() -> Draft202012Validator:
    path = resolve_default_fixture_path().with_suffix(".schema.json")
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("status", sorted(set(SummaryStatus) - {SummaryStatus.OK, SummaryStatus.DEGRADED}))
def test_service_outcomes_cannot_be_stored_as_numeric_observations(status):
    data = _pack()
    data["snapshots"][1]["rows"][0]["status"] = status.value
    assert not _schema().is_valid(data)
    with pytest.raises(ValidationError):
        RiskSummaryFixturePack.model_validate(data)
    snapshot = data["snapshots"][1]
    row = snapshot["rows"][0]
    with pytest.raises(ValidationError, match="status"):
        RiskHistoryPoint(
            node_ref=row["node_ref"],
            measure_type=row["measure_type"],
            value=row["value"],
            date=snapshot["as_of_date"],
            snapshot_id=snapshot["snapshot_id"],
            status=status,
        )


@pytest.mark.parametrize("bad_value", [nan, inf, -inf, True, "123", None])
def test_values_must_be_finite_numbers(bad_value):
    data = _pack()
    data["snapshots"][0]["rows"][0]["value"] = bad_value
    snapshot = data["snapshots"][0]
    row = snapshot["rows"][0]
    with pytest.raises(ValidationError, match="value"):
        RiskHistoryPoint(
            node_ref=row["node_ref"],
            measure_type=row["measure_type"],
            value=bad_value,
            date=snapshot["as_of_date"],
            snapshot_id=snapshot["snapshot_id"],
            status="OK",
        )
    # JSON itself has no non-finite numbers. Also reject them from permissive decoders.
    if not isinstance(bad_value, float):
        assert not _schema().is_valid(data)
    with pytest.raises(ValidationError):
        RiskSummaryFixturePack.model_validate(data)


@pytest.mark.parametrize("flag", [0, 1, "0", "false", "true", None])
def test_snapshot_quality_requires_a_boolean(flag):
    data = _pack()
    data["snapshots"][-1]["is_degraded"] = flag
    assert not _schema().is_valid(data)
    with pytest.raises(ValidationError, match="is_degraded"):
        RiskSummaryFixturePack.model_validate(data)


@pytest.mark.parametrize("position", [0, 1, 2], ids=["history", "comparison", "current"])
@pytest.mark.parametrize("source", ["clean", "row", "snapshot"])
def test_status_is_consistent_from_intake_to_profile(position, source):
    data = _pack()
    affected = data["snapshots"][position]
    if source == "row":
        affected["rows"][0]["status"] = "DEGRADED"
    if source == "snapshot":
        affected["is_degraded"] = True
    assert _schema().is_valid(data)
    pack = RiskSummaryFixturePack.model_validate(data)
    index = pack.build_index()
    anchor = pack.snapshots[-1]
    row = anchor.rows[0]
    scope = row.node_ref, row.measure_type
    pins = dict(snapshot_id=anchor.snapshot_id, fixture_index=index)
    history = get_risk_history(*scope, pack.calendar[0], anchor.as_of_date, **pins)
    summary = get_risk_summary(*scope, anchor.as_of_date, **pins)
    profile = get_risk_change_profile(*scope, anchor.as_of_date, **pins)
    delta = get_risk_delta(*scope, anchor.as_of_date, **pins)

    degraded = source != "clean"
    status = SummaryStatus.DEGRADED if degraded else SummaryStatus.OK
    assert [p.value for p in history.points] == [120, 123, 121]
    assert history.points[position].status is status
    assert history.status is summary.status is profile.status is status
    assert delta.status is (status if position > 0 else SummaryStatus.OK)
    assert summary.delta_abs == profile.delta_abs == delta.delta_abs == -2
    assert summary.history_points_used == profile.history_points_used == (2 if degraded else 3)
    expected_mean = [122, 120.5, 121.5][position] if degraded else 364 / 3
    assert summary.rolling_mean == profile.rolling_mean == expected_mean
    if degraded:
        day = affected["as_of_date"]
        assert f"DEGRADED_HISTORY_DATES:{day}" in profile.status_reasons
        if position > 0:
            reason = ("COMPARE_POINT_DEGRADED:" if position == 1 else "CURRENT_POINT_DEGRADED:") + day
            assert reason in profile.status_reasons and reason in delta.status_reasons
    assert profile == get_risk_change_profile(*scope, anchor.as_of_date, **pins)


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_delta, get_risk_change_profile])
@pytest.mark.parametrize(("prior", "current", "field"), [(1e-308, 120, "delta_pct"), (-1e308, 1e308, "delta_abs")])
def test_overflow_cannot_replay_as_a_missing_delta(operation, prior, current, field):
    data = _pack()
    data["snapshots"][0]["rows"][0]["value"] = prior
    data["snapshots"][1]["rows"][0]["value"] = current
    index = RiskSummaryFixturePack.model_validate(data).build_index()
    anchor = index.pack.snapshots[1]
    row = anchor.rows[0]
    with pytest.raises(ValidationError, match=field):
        operation(row.node_ref, row.measure_type, anchor.as_of_date, snapshot_id=anchor.snapshot_id, fixture_index=index)


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
def test_sample_deviation_overflow_is_a_validation_failure(operation):
    data = _pack()
    data["snapshots"][0]["rows"][0]["value"] = -float_info.max
    data["snapshots"][1]["rows"][0]["value"] = float_info.max
    index = RiskSummaryFixturePack.model_validate(data).build_index()
    anchor = index.pack.snapshots[1]
    row = anchor.rows[0]
    with pytest.raises(ValueError, match="standard deviation"):
        operation(row.node_ref, row.measure_type, anchor.as_of_date, snapshot_id=anchor.snapshot_id, fixture_index=index)


def test_model_boundaries_reject_nonfinite_evidence():
    index = RiskSummaryFixturePack.model_validate(_pack()).build_index()
    first = index.pack.snapshots[0]
    row = first.rows[0]
    summary = get_risk_summary(row.node_ref, row.measure_type, first.as_of_date, fixture_index=index)
    for field in ("current_value", "rolling_std", "rolling_mean", "rolling_min", "rolling_max"):
        with pytest.raises(ValidationError, match=field):
            RiskSummary.model_validate({**summary.model_dump(), field: nan})
    history = get_risk_history(row.node_ref, row.measure_type, first.as_of_date, first.as_of_date, fixture_index=index)
    with pytest.raises(ValidationError, match="finite"):
        RiskHistoryPoint.model_validate({**history.points[0].model_dump(), "value": inf})


@pytest.mark.parametrize("change", [{"is_degraded": None}, {"is_degraded": 0}, {"value": True}, {"value": nan}, {"status": "MISSING_NODE"}])
def test_index_rechecks_unsafe_typed_observations(change):
    pack = RiskSummaryFixturePack.model_validate(_pack())
    snapshot = pack.snapshots[-1]
    if "is_degraded" in change:
        altered = snapshot.model_copy(update=change)
    else:
        row = snapshot.rows[0].model_copy(update=change)
        altered = snapshot.model_copy(update={"rows": (row,)})
    unsafe = pack.model_copy(update={"snapshots": (*pack.snapshots[:-1], altered)})
    with pytest.raises(ValueError):
        unsafe.build_index()


@pytest.mark.parametrize("field", ["service_version", "data_version", "snapshot_id"])
def test_whitespace_pins_are_rejected_in_packs_and_saved_evidence(field):
    data = _pack()
    index = RiskSummaryFixturePack.model_validate(data).build_index()
    snapshot = index.pack.snapshots[-1]
    row = snapshot.rows[0]
    summary = get_risk_summary(row.node_ref, row.measure_type, snapshot.as_of_date, fixture_index=index)
    saved = summary.model_dump()
    saved[field] = "   "
    with pytest.raises(ValidationError, match=field):
        type(summary).model_validate(saved)
    if field == "snapshot_id":
        data["snapshots"][-2][field] = "   "
        history = get_risk_history(row.node_ref, row.measure_type, index.pack.snapshots[0].as_of_date, snapshot.as_of_date, fixture_index=index)
        saved_history = history.model_dump()
        saved_history["points"][-2][field] = "   "
        with pytest.raises(ValidationError, match=field):
            type(history).model_validate(saved_history)
    else:
        data[field] = "   "
    assert not _schema().is_valid(data)
    with pytest.raises(ValidationError, match=field):
        RiskSummaryFixturePack.model_validate(data)
