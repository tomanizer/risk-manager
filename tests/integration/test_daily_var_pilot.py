"""Evidence, routing and reproduction checks for the offline Sterling Curve exercise."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from types import ModuleType

import pytest

from src.modules.controls_integrity import ControlsIntegrityFixturePack, validate_assessment
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack
from src.orchestrators.daily_risk_investigation import DailyRunResultV2, start_daily_run_v2


@pytest.fixture(scope="module")
def generate() -> ModuleType:
    # Load the standalone example in this checkout without importing a package named "examples".
    script = Path(__file__).resolve().parents[2] / "examples" / "daily_var_pilot" / "generate.py"
    spec = importlib.util.spec_from_file_location("daily_var_pilot_generator", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def packet(generate: ModuleType) -> bytes:
    return generate.build_packet()


@pytest.fixture(scope="module")
def cases(packet: bytes) -> dict:
    data = json.loads(packet)
    return {case["id"]: case for case in [*data["cases"], data["correction"]]}


def test_published_exercise_is_byte_identical(generate: ModuleType, packet: bytes) -> None:
    assert sha256(packet).hexdigest() == generate.PACKET_SHA256
    worksheet = generate.render(packet)
    assert sha256(worksheet).hexdigest() == generate.PILOT_SHA256
    assert worksheet == generate.PILOT.read_bytes()


def test_every_saved_result_replays_from_pinned_packs(generate: ModuleType, cases: dict) -> None:
    assert list(cases) == ["W", *(f"D{i}" for i in range(1, 11)), "D10R"]
    assert len({item["run"]["run_id"] for item in cases.values()}) == 12
    for (slot, item), (release, risk, controls) in zip(cases.items(), generate.releases(), strict=True):
        assert slot == release["id"]
        saved = DailyRunResultV2.model_validate_json(json.dumps(item["run"]))
        risk = RiskSummaryFixturePack.model_validate_json(risk.model_dump_json())
        controls = ControlsIntegrityFixturePack.model_validate_json(controls.model_dump_json())
        index = controls.build_index()
        replay = start_daily_run_v2(
            saved.as_of_date,
            saved.snapshot_id,
            saved.candidate_targets,
            saved.measure_type,
            risk_fixture_index=risk.build_index(),
            controls_fixture_index=index,
            unit=saved.unit,
            supersedes_run_id=saved.supersedes_run_id,
        )
        assert replay.model_dump_json() == saved.model_dump_json(), slot
        (target,) = saved.targets
        validate_assessment(target.assessment, controls_fixture_index=index)
        source = item["source"]
        assert source["node"] == target.node_ref.model_dump(mode="json")
        assert source["unit"] == saved.unit == "GBP_MILLIONS"
        assert source["measure_type"] == saved.measure_type == "VAR_1D_99"
        assert source["as_of"] == saved.as_of_date.isoformat()
        assert source["snapshot_id"] == saved.snapshot_id
        assert source["checks"] == [row.model_dump(mode="json") for row in controls.snapshots[0].rows]
        assert len(saved.profile_dates) == 60
        assert saved.profile_dates == risk.calendar[-60:]
        assert source["history"] == [
            dict(date=p.date.isoformat(), snapshot_id=p.snapshot_id, value=p.value, status=p.status) for p in target.history.points
        ]


def test_cases_see_only_available_evidence(cases: dict) -> None:
    dates = set()
    for slot, item in cases.items():
        source = item["source"]
        assert source["as_of"] < source["published"] < source["controls_published"] <= source["review_at"]
        assert all(datetime.fromisoformat(note["time"]) <= datetime.fromisoformat(source["review_at"]) for note in source["notes"])
        if slot == "D10R":
            assert source["cutoff"] < source["published"]
        else:
            assert source["review_at"] == source["cutoff"]
            assert item["run"]["supersedes_run_id"] is None
            if slot != "W":
                dates.update(point["date"] for point in source["history"])
    assert len(dates) == 69
    assert cases["D7"]["source"]["history"][-2]["date"] == "2026-08-28"
    for slot in ("D7", "D8", "D9", "D10", "D10R"):
        (point,) = (p for p in cases[slot]["source"]["history"] if p["date"] == "2026-09-01")
        if slot in ("D7", "D8"):
            assert (point["snapshot_id"], point["status"]) == ("SYN-2026-09-01-R1", "DEGRADED")
        else:
            assert (point["snapshot_id"], point["status"]) == ("SYN-2026-09-01-R2", "OK")
    first, later = cases["D10"], cases["D10R"]
    assert first["source"]["cutoff"] == later["source"]["cutoff"]
    assert first["source"]["history"][:-1] == later["source"]["history"][:-1]
    assert later["run"]["supersedes_run_id"] == first["run"]["run_id"]
    assert first["run"]["targets"][0]["profile"]["delta_abs"] > 0 > later["run"]["targets"][0]["profile"]["delta_abs"]


def test_missing_failed_and_degraded_sources_stay_visible(cases: dict) -> None:
    targets = {slot: item["run"]["targets"][0] for slot, item in cases.items()}
    assert targets["D3"]["profile"]["delta_abs"] == 0
    assert targets["D3"]["handoff_status"] == "HOLD_BLOCKING_TRUST"
    assert targets["D3"]["assessment"]["check_results"][3]["evidence_refs"][0]["evidence_id"] == "EX-03"
    warning = cases["D4"]["source"]["checks"][3]
    assert warning["is_row_degraded"] and warning["reason_codes"] == ["RECONCILIATION_WARN"]
    assert targets["D4"]["assessment"]["check_results"][3]["reason_codes"] == ["CONTROL_ROW_DEGRADED", "RECONCILIATION_WARN"]
    assert targets["D4"]["handoff_status"] == "PROCEED_WITH_CAVEAT"
    assert len(cases["D6"]["source"]["checks"]) == 4
    assert targets["D6"]["assessment"]["check_results"][4]["reason_codes"] == ["CHECK_RESULT_MISSING"]
    assert targets["D6"]["handoff_status"] == "HOLD_UNRESOLVED_TRUST"
    assert targets["D7"]["quality"] == "CURRENT_DEGRADED"
    assert targets["D8"]["quality"] == "COMPARISON_DEGRADED"
    for slot, target in targets.items():
        assert target["profile"]["history_points_used"] == (59 if slot in ("D7", "D8") else 60)
        interpretation_skipped = slot in ("D3", "D6", "D7", "D8")
        assert (target["quant_interpretation"] is None) == interpretation_skipped
        assert (target["time_series_assessment"] is None) == interpretation_skipped
        assert target["driver_status"] == ("NOT_ASSESSED" if interpretation_skipped else "UNCONFIRMED")
