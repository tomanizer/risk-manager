"""One populated point has the same meaning across all retrieval surfaces."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from math import inf, isfinite, nan, nextafter
from sys import float_info
from unittest.mock import patch

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from src.modules.risk_analytics import get_risk_change_profile, get_risk_delta, get_risk_history, get_risk_summary, validate_profile_history
from src.modules.risk_analytics.contracts import (
    RiskChangeProfile,
    RiskDelta,
    RiskHistoryPoint,
    RiskHistorySeries,
    RiskSummary,
    SummaryStatus,
    VolatilityChangeFlag,
    VolatilityRegime,
)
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
    with patch("src.modules.risk_analytics.service.emit_operation") as emit:
        validate_profile_history(summary, history, fixture_index=index)
    emit.assert_not_called()


@pytest.mark.parametrize("missing", [False, True])
def test_history_must_contain_every_available_observation_with_its_original_identity(missing):
    data = _pack()
    if missing:
        del data["snapshots"][1]
    index = RiskSummaryFixturePack.model_validate(data).build_index()
    anchor = index.pack.snapshots[-1]
    row = anchor.rows[0]
    scope = row.node_ref, row.measure_type
    summary = get_risk_summary(*scope, anchor.as_of_date, fixture_index=index)
    history = get_risk_history(*scope, index.pack.calendar[0], anchor.as_of_date, fixture_index=index)
    validate_profile_history(summary, history, fixture_index=index)
    first, *rest = history.points
    for points in (
        rest,
        (first, first, *rest),
        (first.model_copy(update={"snapshot_id": "foreign"}), *rest),
        (first.model_copy(update={"value": first.value + 1}), *rest),
        (first.model_copy(update={"status": SummaryStatus.DEGRADED}), *rest),
    ):
        with pytest.raises(ValueError, match="history"):
            validate_profile_history(summary, history.model_copy(update={"points": tuple(points)}), fixture_index=index)
    for changes in (
        {"snapshot_id": "foreign"},
        {"service_version": "other"},
        {"history_points_used": 99},
        {"compare_to_date": None},
        {"rolling_mean": 0},
    ):
        with pytest.raises(ValueError, match="summary"):
            validate_profile_history(summary.model_copy(update=changes), history, fixture_index=index)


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


def _saved_outputs() -> dict[type, dict]:
    """One valid saved payload per typed output that carries a replay identifier."""
    index = RiskSummaryFixturePack.model_validate(_pack()).build_index()
    anchor = index.pack.snapshots[-1]
    row = anchor.rows[0]
    scope = row.node_ref, row.measure_type
    history = get_risk_history(*scope, index.pack.calendar[0], anchor.as_of_date, fixture_index=index)
    outputs = [
        history,
        history.points[0],
        get_risk_summary(*scope, anchor.as_of_date, fixture_index=index),
        get_risk_delta(*scope, anchor.as_of_date, fixture_index=index),
        get_risk_change_profile(*scope, anchor.as_of_date, fixture_index=index),
    ]
    return {type(output): output.model_dump() for output in outputs}


def _index_of(values: list[float]):
    """Index one clean observation per consecutive date, so the pack is complete."""
    data = _pack()
    row = data["snapshots"][0]["rows"][0]
    data["calendar"] = [(date(2026, 1, 1) + timedelta(days=offset)).isoformat() for offset in range(len(values))]
    data["snapshots"] = [
        {"snapshot_id": f"SNAP-{day}", "as_of_date": day, "is_degraded": False, "rows": [{**row, "value": value, "status": "OK"}]}
        for day, value in zip(data["calendar"], values, strict=True)
    ]
    return RiskSummaryFixturePack.model_validate(data).build_index()


def _call_at_last_date(operation, index):
    anchor = index.pack.snapshots[-1]
    row = anchor.rows[0]
    return operation(row.node_ref, row.measure_type, anchor.as_of_date, snapshot_id=anchor.snapshot_id, fixture_index=index)


BAD_IDENTIFIERS = ["", "   ", b"PINNED", 7, None]


@pytest.mark.parametrize("bad_identifier", BAD_IDENTIFIERS)
@pytest.mark.parametrize("field", ["service_version", "data_version", "snapshot_id"])
def test_pack_identifiers_must_be_nonblank_strings(field, bad_identifier):
    data = _pack()
    owner = data["snapshots"][1] if field == "snapshot_id" else data
    owner[field] = bad_identifier
    if not isinstance(bad_identifier, bytes):  # JSON has no byte strings.
        assert not _schema().is_valid(data)
    with pytest.raises(ValidationError, match=field):
        RiskSummaryFixturePack.model_validate(data)


@pytest.mark.parametrize("bad_identifier", BAD_IDENTIFIERS)
@pytest.mark.parametrize(
    ("model", "field"),
    [
        (RiskHistoryPoint, "snapshot_id"),
        (RiskHistorySeries, "service_version"),
        *[(model, field) for model in (RiskSummary, RiskDelta, RiskChangeProfile) for field in ("snapshot_id", "data_version", "service_version")],
    ],
)
def test_output_identifiers_must_be_nonblank_strings(model, field, bad_identifier):
    saved = _saved_outputs()[model]
    assert model.model_validate(saved)
    with pytest.raises(ValidationError, match=field):
        model.model_validate({**saved, field: bad_identifier})


@pytest.mark.parametrize("value", [125, 125.5])
def test_finite_integers_and_floats_are_accepted(value):
    data = _pack()
    data["snapshots"][0]["rows"][0]["value"] = value
    assert _schema().is_valid(data)
    index = RiskSummaryFixturePack.model_validate(data).build_index()
    first = index.pack.snapshots[0]
    row = first.rows[0]
    point = get_risk_history(row.node_ref, row.measure_type, first.as_of_date, first.as_of_date, fixture_index=index).points[0]
    direct = RiskHistoryPoint.model_validate({**point.model_dump(), "value": value})
    for accepted in (row.value, point.value, direct.value):
        assert accepted == value
        assert type(accepted) is float


def test_integer_outside_binary64_range_is_rejected():
    data = _pack()
    data["snapshots"][0]["rows"][0]["value"] = 10**400
    with pytest.raises(ValidationError, match="value"):
        RiskSummaryFixturePack.model_validate(data)
    with pytest.raises(ValidationError, match="value"):
        RiskHistoryPoint.model_validate({**_saved_outputs()[RiskHistoryPoint], "value": 10**400})


def _with_unchecked_value(value) -> RiskSummaryFixturePack:
    pack = RiskSummaryFixturePack.model_validate(_pack())
    last = pack.snapshots[-1]
    altered = last.model_copy(update={"rows": (last.rows[0].model_copy(update={"value": value}),)})
    return pack.model_copy(update={"snapshots": (*pack.snapshots[:-1], altered)})


@pytest.mark.parametrize("bad_identifier", BAD_IDENTIFIERS)
@pytest.mark.parametrize("field", ["service_version", "data_version", "snapshot_id"])
def test_index_rechecks_unsafe_identifiers(field, bad_identifier):
    pack = RiskSummaryFixturePack.model_validate(_pack())
    if field == "snapshot_id":
        altered = pack.snapshots[-1].model_copy(update={field: bad_identifier})
        unsafe = pack.model_copy(update={"snapshots": (*pack.snapshots[:-1], altered)})
    else:
        unsafe = pack.model_copy(update={field: bad_identifier})
    with pytest.raises(ValueError):
        unsafe.build_index()


def test_index_rejects_unsafe_oversized_integer():
    with pytest.raises(ValueError):
        _with_unchecked_value(10**400).build_index()


def test_index_uses_the_revalidated_pack():
    unchecked = _with_unchecked_value(125)
    assert type(unchecked.snapshots[-1].rows[0].value) is int
    index = unchecked.build_index()
    anchor = index.pack.snapshots[-1]
    indexed = index.get_row(anchor.snapshot_id, anchor.rows[0].node_ref, anchor.rows[0].measure_type)
    assert indexed.value == 125
    assert type(indexed.value) is float
    assert type(anchor.rows[0].value) is float


@pytest.mark.parametrize("container", [set, frozenset])
@pytest.mark.parametrize("field", ["snapshots", "rows"])
def test_index_rejects_unordered_containers(field, container):
    pack = RiskSummaryFixturePack.model_validate(_pack())
    if field == "snapshots":
        unsafe = pack.model_copy(update={"snapshots": container(pack.snapshots)})
    else:
        last = pack.snapshots[-1]
        altered = last.model_copy(update={"rows": container(last.rows)})
        unsafe = pack.model_copy(update={"snapshots": (*pack.snapshots[:-1], altered)})
    with pytest.raises(ValueError, match="invalid container") as caught:
        unsafe.build_index()
    assert type(caught.value.__cause__) is TypeError


def test_index_converts_only_the_dump_error():
    pack = RiskSummaryFixturePack.model_validate(_pack())
    with patch.object(RiskSummaryFixturePack, "model_validate", side_effect=TypeError("not from the dump")):
        with pytest.raises(TypeError, match="not from the dump"):
            pack.build_index()


def _pack_digest(pack: RiskSummaryFixturePack) -> str:
    canonical = json.dumps(pack.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_index_accepts_a_valid_pack_unchanged():
    pack = RiskSummaryFixturePack.model_validate(_pack())
    before = _pack_digest(pack)
    index = pack.build_index()
    assert index.pack == pack
    assert _pack_digest(index.pack) == _pack_digest(pack) == before


@pytest.mark.parametrize("model", [RiskSummary, RiskDelta, RiskChangeProfile])
@pytest.mark.parametrize(
    ("field", "values"),
    [
        ("previous_value", {"current_value": 1.0, "previous_value": inf}),
        # These infinities match the model's own arithmetic, so only finiteness rejects them.
        ("delta_abs", {"current_value": 1e308, "previous_value": -1e308, "delta_abs": inf}),
        ("delta_pct", {"current_value": 120.0, "previous_value": 1e-308, "delta_abs": 120.0, "delta_pct": inf}),
    ],
)
def test_direct_construction_rejects_infinite_comparison_fields(model, field, values):
    saved = _saved_outputs()[model]
    for derived in ("delta_abs", "delta_pct"):
        del saved[derived]
    with pytest.raises(ValidationError, match=rf"{field}\n  Input should be a finite number"):
        model(**{**saved, **values})


@pytest.mark.parametrize("model", [RiskSummary, RiskDelta, RiskChangeProfile])
@pytest.mark.parametrize("field", ["previous_value", "delta_abs", "delta_pct"])
def test_direct_construction_rejects_nan_comparison_fields(model, field):
    saved = _saved_outputs()[model]
    assert saved[field] is not None
    with pytest.raises(ValidationError):
        model(**{**saved, field: nan})


def test_short_window_deviation_overflow_raises_when_baseline_is_finite():
    index = _index_of([0.0] * 50 + [-float_info.max] * 5 + [float_info.max] * 5)
    summary = _call_at_last_date(get_risk_summary, index)
    assert summary.history_points_used == 60
    assert isfinite(summary.rolling_std)
    with pytest.raises(ValueError, match="standard deviation"):
        _call_at_last_date(get_risk_change_profile, index)


def test_overflowing_volatility_ratio_keeps_the_existing_bands():
    profile = _call_at_last_date(get_risk_change_profile, _index_of([1e300, -1e300] * 10 + [1e-10] * 2))
    assert profile.rolling_std / max(abs(profile.current_value), abs(profile.rolling_mean)) == inf
    populated = [value for value in profile.model_dump().values() if isinstance(value, float)]
    assert len(populated) == 8
    assert all(isfinite(value) for value in populated)
    assert profile.status is SummaryStatus.OK
    assert profile.volatility_regime is VolatilityRegime.HIGH


LIVE_DEFECTS = ["clean", "degraded-row", "degraded-snapshot", "missing-row", "missing-snapshot"]


def _live_index(count=65, defect="clean", at=-2, values=None):
    """Dated observations with at most one defect, by default on the comparison date."""
    values = values or [100.0 + 7 * day % 11 for day in range(count)]
    data = _index_of(values).pack.model_dump(mode="json")
    affected = data["snapshots"][at]
    if defect == "degraded-row":
        affected["rows"][0]["status"] = "DEGRADED"
    elif defect == "degraded-snapshot":
        affected["is_degraded"] = True
    elif defect == "missing-row":
        affected["rows"] = []
    elif defect == "missing-snapshot":
        del data["snapshots"][at]
    return RiskSummaryFixturePack.model_validate(data).build_index()


def _live_pair(index, operation=get_risk_change_profile, anchor=-1, **options):
    """One result and the default history that belongs to it."""
    calendar = index.pack.calendar
    end = calendar.index(calendar[anchor])
    row = index.pack.snapshots[-1].rows[0]
    scope = row.node_ref, row.measure_type
    history = get_risk_history(*scope, calendar[max(0, end - 59)], calendar[end], fixture_index=index)
    return operation(*scope, calendar[end], fixture_index=index, **options), history


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
@pytest.mark.parametrize("defect", LIVE_DEFECTS)
@pytest.mark.parametrize("anchor", [0, 3, 59, 64])
def test_live_check_accepts_every_default_result(operation, defect, anchor):
    # The anchor observation must exist, so gaps fall just before it, or after the first date.
    at = max(1, anchor - 1) if "missing" in defect else anchor
    index = _live_index(defect=defect, at=at)
    result, history = _live_pair(index, operation, anchor)
    before = result.model_dump(), history.model_dump()
    service = "src.modules.risk_analytics.service."
    with (
        patch(service + "emit_operation") as emit,
        patch(service + "get_risk_summary") as summary_call,
        patch(service + "get_risk_history") as history_call,
        patch(service + "get_risk_change_profile") as profile_call,
        patch(service + "get_risk_delta") as delta_call,
    ):
        assert validate_profile_history(result, history, fixture_index=index) is None
        reloaded = type(result).model_validate_json(result.model_dump_json()), RiskHistorySeries.model_validate_json(history.model_dump_json())
        assert validate_profile_history(*reloaded, fixture_index=index) is None
    for call in (emit, summary_call, history_call, profile_call, delta_call):
        call.assert_not_called()
    assert (result.model_dump(), history.model_dump()) == before


def test_live_check_accepts_a_summary_whose_short_window_deviation_overflows():
    # Only a profile needs the short window, so a returned summary stays valid.
    index = _index_of([0.0] * 50 + [-float_info.max] * 5 + [float_info.max] * 5)
    summary, history = _live_pair(index, get_risk_summary)
    validate_profile_history(summary, history, fixture_index=index)


def test_live_check_treats_signed_zeros_as_equal():
    index = _live_index(values=[0.0] * 6)
    profile, history = _live_pair(index)
    zeros = ("current_value", "previous_value", "delta_abs", "rolling_mean", "rolling_std", "rolling_min", "rolling_max")
    negative = profile.model_copy(update=dict.fromkeys(zeros, -0.0))
    points = tuple(point.model_copy(update={"value": -0.0}) for point in history.points)
    validate_profile_history(negative, history.model_copy(update={"points": points}), fixture_index=index)


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
def test_live_check_covers_the_default_request_only(operation):
    clean = _live_index()
    other_day, history = _live_pair(clean, operation, compare_to_date=clean.pack.calendar[-3])
    with pytest.raises(ValueError, match="summary"):
        validate_profile_history(other_day, history, fixture_index=clean)
    gap = _live_index(defect="missing-row", at=-5)
    strict, history = _live_pair(gap, operation, require_complete=True)
    with pytest.raises(ValueError, match="summary"):
        validate_profile_history(strict, history, fixture_index=gap)
    summary, _ = _live_pair(gap, operation)
    strict_history = get_risk_history(
        history.node_ref, history.measure_type, history.start_date, history.end_date, require_complete=True, fixture_index=gap
    )
    with pytest.raises(ValueError, match="history"):
        validate_profile_history(summary, strict_history, fixture_index=gap)


def test_live_check_requires_a_pinned_target():
    index = _live_index()
    profile, history = _live_pair(index)
    other_scope = profile.node_ref.model_copy(update={"node_id": "UNKNOWN"})
    for change in (
        {"snapshot_id": "foreign"},
        {"snapshot_id": index.pack.snapshots[-2].snapshot_id},
        {"as_of_date": index.pack.calendar[-2]},
        {"node_ref": other_scope},
        {"measure_type": "ES_97_5"},
    ):
        altered = profile.model_copy(update=change)
        if "measure_type" in change:
            altered = type(profile).model_validate({**profile.model_dump(), **change})
        with pytest.raises(ValueError, match="pinned target"):
            validate_profile_history(altered, history, fixture_index=index)


NUMERIC_FIELDS = ("current_value", "previous_value", "delta_abs", "delta_pct", "rolling_mean", "rolling_std", "rolling_min", "rolling_max")
OTHER_SUMMARY_CHANGES = {
    "node_level": "BOOK",
    "hierarchy_scope": "LEGAL_ENTITY",
    "legal_entity_id": "LE-OTHER",
    "compare_to_date": date(2026, 1, 2),
    "history_points_used": 59,
    "status": SummaryStatus.DEGRADED,
    "status_reasons": ("MISSING_HISTORY_DATES:2026-01-02",),
    "data_version": "other",
    "service_version": "other",
    "generated_at": None,
}


@pytest.mark.parametrize("operation", [get_risk_summary, get_risk_change_profile])
@pytest.mark.parametrize("field", [*NUMERIC_FIELDS, *OTHER_SUMMARY_CHANGES])
def test_live_check_compares_every_summary_field(operation, field):
    index = _live_index()
    result, history = _live_pair(index, operation)
    original = getattr(result, field)
    # The next representable number shows that no tolerance applies.
    altered = nextafter(original, inf) if field in NUMERIC_FIELDS else OTHER_SUMMARY_CHANGES[field]
    for value in (altered, None):
        if value == original:
            continue
        with pytest.raises(ValueError, match="summary"):
            validate_profile_history(result.model_copy(update={field: value}), history, fixture_index=index)


def test_live_field_cases_cover_the_whole_summary():
    pinned_target = {"node_ref", "measure_type", "as_of_date", "snapshot_id"}
    assert set(RiskSummary.model_fields) == {*NUMERIC_FIELDS, *OTHER_SUMMARY_CHANGES, *pinned_target}


@pytest.mark.parametrize("count", [3, 60], ids=["insufficient", "classified"])
@pytest.mark.parametrize(("field", "values"), [("volatility_regime", VolatilityRegime), ("volatility_change_flag", VolatilityChangeFlag)])
def test_live_check_compares_both_volatility_classifications(count, field, values):
    index = _live_index()
    profile, history = _live_pair(index, anchor=count - 1)
    original = getattr(profile, field)
    assert (original == "INSUFFICIENT_HISTORY") == (count == 3)
    validate_profile_history(profile, history, fixture_index=index)
    for other in set(values) - {original}:
        with pytest.raises(ValueError, match="volatility"):
            validate_profile_history(profile.model_copy(update={field: other}), history, fixture_index=index)


def test_live_check_compares_every_history_field():
    index = _live_index(defect="missing-row", at=-5)
    profile, history = _live_pair(index)
    first, second, *rest = history.points
    gap = index.pack.snapshots[-5]
    invented = first.model_copy(update={"date": gap.as_of_date, "snapshot_id": gap.snapshot_id})
    renamed = history.node_ref.model_copy(update={"node_name": "Renamed"})
    es = type(history.measure_type)("ES_97_5")
    changes = [
        {"points": (second, first, *rest)},
        {"points": (*history.points[:-4], invented, *history.points[-4:])},
        {"points": (first.model_copy(update={"value": nextafter(first.value, inf)}), second, *rest)},
        {"points": (first.model_copy(update={"node_ref": renamed}), second, *rest)},
        {"points": (first.model_copy(update={"measure_type": es}), second, *rest)},
        {"start_date": index.pack.calendar[0]},
        {"end_date": index.pack.calendar[-2]},
        {"node_ref": renamed},
        {"measure_type": es},
        {"status": SummaryStatus.OK},
        {"status_reasons": ()},
        {"service_version": "other"},
    ]
    assert {field for change in changes for field in change} == set(RiskHistorySeries.model_fields)
    for change in changes:
        with pytest.raises(ValueError, match="history"):
            validate_profile_history(profile, history.model_copy(update=change), fixture_index=index)
