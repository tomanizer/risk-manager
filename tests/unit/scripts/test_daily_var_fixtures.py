"""The demonstration must earn its labels through the normal service paths."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError, fields
from datetime import date
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from scripts.daily_var_fixtures import CALENDAR, CASE_LABELS, MEASURE, MISSING_BOOK, RATES, DailyVarCase, build_case
from src.modules.controls_integrity import REQUIRED_CHECK_ORDER, IntegrityAssessment, TrustState, get_integrity_assessment
from src.modules.controls_integrity.fixtures import loader as controls_loader
from src.modules.risk_analytics import RiskChangeProfile, get_risk_change_profile, get_risk_history
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef
from src.modules.risk_analytics.fixtures import loader as risk_loader
from src.shared import EvidenceRef, ServiceError

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FIXTURES = _REPO_ROOT / "fixtures"

# Copied from PRD-5.1-v2, "Pack construction". A mismatch is a content change:
# never update a digest here without a new data_version and a PRD update.
_PINNED_DIGESTS = {
    "demo-gbp-millions-jump-v1": "93572059b962cc470c16613d750d66bf5da07138e08b1a320816b98651cd157c",
    "demo-gbp-millions-flat-v1": "02cbc67ee863bf13275eeb63f3277ecaa813d561ef84446b1922accbb76cd7b5",
    "demo-gbp-millions-unstable-v1": "e24fe32a8c605a72ac17ea934a0bcba3a3804b4ca3ce6947292017712e85a90a",
    "demo-gbp-millions-revision-v1": "b31e3c95afd47259ea509cb5b78beb22b332236b69f68efaa9ad31fc41d47522",
    "demo-gbp-millions-revision-v2": "c3b2fff1f0b241a839d9f1470ccb87887a93194060986c87fe777ed69dcdd912",
    "demo-gbp-millions-gap-v1": "52c022e9e8d20abb3d84e02ed27f239339cf604cb4540bf84c2ad9dcd63373b8",
    "demo-controls-clean-v1": "ddb727e61eb1ec6b5be10028a9eaf180adcaf6f3d3536fb68dbb5e7d64cf53e3",
    "demo-controls-failed-v1": "94c1ed149cb82c0c54acab8d0dc8b8611b8eb84f79e3f446ffe82a697b77b0f3",
    "demo-controls-gap-v1": "53fc3affb2aa12d5545f0146fb1d6cceda38cdf5a47426fca400c63da3c77462",
}

# Case key: label, risk version, control version, targets, snapshot, supersedes.
_CASES = {
    "jump": ("Daily increase", "jump-v1", "clean-v1", (RATES,), "DEMO-2026-03-27", None),
    "flat": ("Unchanged VaR", "flat-v1", "clean-v1", (RATES,), "DEMO-2026-03-27", None),
    "unstable": ("Small move, wide dispersion", "unstable-v1", "clean-v1", (RATES,), "DEMO-2026-03-27", None),
    "failed": ("Reconciliation break", "jump-v1", "failed-v1", (RATES,), "DEMO-2026-03-27", None),
    "flat-failed": ("Break on a flat day", "flat-v1", "failed-v1", (RATES,), "DEMO-2026-03-27", None),
    "degraded-prior": ("Questionable prior", "revision-v1", "clean-v1", (RATES,), "DEMO-2026-03-27", None),
    "corrected": ("Corrected comparison", "revision-v2", "clean-v1", (RATES,), "DEMO-2026-03-27", "degraded-prior"),
    "history-gap": ("Gap in history", "gap-v1", "gap-v1", (RATES,), "DEMO-2026-03-27", None),
    "missing-book": ("Missing book", "jump-v1", "clean-v1", (RATES, MISSING_BOOK), "DEMO-2026-03-27", None),
    "blocked": ("Missing snapshot", "jump-v1", "clean-v1", (RATES,), "DEMO-UNAVAILABLE", None),
}
_ASSESSED_CASES = [key for key in _CASES if key != "blocked"]

# Prior, current, delta_abs, delta_pct, points, mean, sample std, min, max, regime, change flag, status, reasons.
_JUMP_ROW = (100.0, 120.0, 20.0, 0.2, 60, 99.630000, 3.130187, 95.7, 120.0, "LOW", "RISING", "OK", ())
_FLAT_ROW = (100.0, 100.0, 0.0, 0.0, 60, 99.296667, 1.629284, 95.7, 102.3, "LOW", "STABLE", "OK", ())
_UNSTABLE_ROW = (100.0, 101.0, 1.0, 0.01, 60, 101.393333, 16.709095, 72.2, 131.0, "ELEVATED", "FALLING", "OK", ())
_PROVISIONAL_REASONS = ("COMPARE_POINT_DEGRADED:2026-03-26", "DEGRADED_HISTORY_DATES:2026-03-26")
_PROVISIONAL_ROW = (96.8, 120.0, 23.2, 0.239669, 59, 99.623729, 3.156675, 95.7, 120.0, "LOW", "RISING", "DEGRADED", _PROVISIONAL_REASONS)
_GAP_REASONS = ("MISSING_HISTORY_DATES:2026-02-18,2026-02-19,2026-02-20",)
_GAP_ROW = (100.0, 120.0, 20.0, 0.2, 57, 99.666667, 3.206986, 95.7, 120.0, "LOW", "RISING", "DEGRADED", _GAP_REASONS)


def _digest(pack):
    canonical = json.dumps(pack.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _profile(case, target):
    return get_risk_change_profile(target, case.measure_type, case.as_of_date, snapshot_id=case.snapshot_id, fixture_index=case.risk)


def _history(case, target):
    return get_risk_history(target, case.measure_type, CALENDAR[0], CALENDAR[-1], snapshot_id=case.snapshot_id, fixture_index=case.risk)


def _assessment(case, target):
    return get_integrity_assessment(
        target, case.measure_type, case.as_of_date, case.snapshot_id, risk_fixture_index=case.risk, controls_fixture_index=case.controls
    )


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


@pytest.mark.parametrize("key", CASE_LABELS)
def test_demo_packs_match_interchange_schemas(key):
    case = build_case(key)
    for pack, schema_file in (
        (case.risk.pack, "risk_analytics/risk_summary_fixture_pack.schema.json"),
        (case.controls.pack, "controls_integrity/normalized_controls_fixture_pack.schema.json"),
    ):
        schema = json.loads((_FIXTURES / schema_file).read_text(encoding="utf-8"))
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(pack.model_dump(mode="json"))
        assert type(pack).model_validate_json(pack.model_dump_json()) == pack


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


def test_every_pack_matches_its_pinned_digest():
    seen = {}
    for key in CASE_LABELS:
        case = build_case(key)
        for pack in (case.risk.pack, case.controls.pack):
            assert _digest(pack) == _PINNED_DIGESTS[pack.data_version], (key, pack.data_version)
            seen[pack.data_version] = pack.service_version
    assert seen == {
        version: "risk-summary-fixture-pack-v1" if version.startswith("demo-gbp-millions-") else "controls-integrity-fixture-pack-v1"
        for version in _PINNED_DIGESTS
    }


def test_new_process_with_another_hash_seed_builds_identical_bytes():
    program = """
import json
from scripts.daily_var_fixtures import CASE_LABELS, build_case
cases = {key: build_case(key) for key in CASE_LABELS}
print(json.dumps({key: [case.risk.pack.model_dump_json(), case.controls.pack.model_dump_json()] for key, case in cases.items()}))
"""
    seed = "2" if os.environ.get("PYTHONHASHSEED") == "1" else "1"
    child = subprocess.run(
        [sys.executable, "-c", program],
        cwd=_REPO_ROOT,
        env={**os.environ, "PYTHONHASHSEED": seed},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert child.returncode == 0, child.stderr
    here = {key: build_case(key) for key in CASE_LABELS}
    expected = {key: [case.risk.pack.model_dump_json(), case.controls.pack.model_dump_json()] for key, case in here.items()}
    assert json.loads(child.stdout) == expected


def test_public_scope_and_labels_match_the_contract():
    assert MEASURE is MeasureType.VAR_1D_99
    assert RATES == NodeRef(
        hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
        legal_entity_id="LE-UK-BANK",
        node_level=NodeLevel.DESK,
        node_id="DESK_RATES_MACRO",
        node_name="Rates Macro",
    )
    assert MISSING_BOOK == NodeRef(
        hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
        legal_entity_id="LE-UK-BANK",
        node_level=NodeLevel.BOOK,
        node_id="BOOK_UK_SWAPS",
        node_name="UK Swaps",
    )
    assert isinstance(CALENDAR, tuple)
    assert list(CASE_LABELS.items()) == [(key, expected[0]) for key, expected in _CASES.items()]
    assert {field.name for field in fields(DailyVarCase)} == {
        "risk",
        "controls",
        "snapshot_id",
        "candidate_targets",
        "supersedes",
        "as_of_date",
        "measure_type",
    }


@pytest.mark.parametrize("key", _CASES)
def test_case_request_and_pack_pairing(key):
    _, risk_version, control_version, targets, snapshot_id, supersedes = _CASES[key]
    case, again = build_case(key), build_case(key)
    assert case.risk.pack.data_version == f"demo-gbp-millions-{risk_version}"
    assert case.controls.pack.data_version == f"demo-controls-{control_version}"
    assert case.controls.pack.calendar_basis == "Synthetic weekdays from 2026-01-05 to 2026-03-27 inclusive"
    assert case.candidate_targets == targets
    assert case.snapshot_id == snapshot_id
    assert case.supersedes == supersedes
    assert case.as_of_date == date(2026, 3, 27)
    assert case.measure_type is MEASURE
    assert case.risk is not again.risk
    assert case.controls is not again.controls
    with pytest.raises(FrozenInstanceError):
        case.snapshot_id = "changed"


def test_default_case_is_jump():
    default, jump = build_case(), build_case("jump")
    assert (default.risk.pack, default.controls.pack) == (jump.risk.pack, jump.controls.pack)
    assert (default.snapshot_id, default.candidate_targets, default.supersedes) == (jump.snapshot_id, jump.candidate_targets, jump.supersedes)


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("jump", _JUMP_ROW),
        ("failed", _JUMP_ROW),
        ("missing-book", _JUMP_ROW),
        ("corrected", _JUMP_ROW),
        ("flat", _FLAT_ROW),
        ("flat-failed", _FLAT_ROW),
        ("unstable", _UNSTABLE_ROW),
        ("degraded-prior", _PROVISIONAL_ROW),
        ("history-gap", _GAP_ROW),
    ],
)
def test_risk_change_profile_matches_every_expected_column(key, expected):
    profile = _profile(build_case(key), RATES)
    assert isinstance(profile, RiskChangeProfile)
    prior, current, delta_abs, delta_pct, points, mean, std, minimum, maximum, regime, flag, status, reasons = expected
    actual = (
        profile.previous_value,
        profile.current_value,
        profile.delta_abs,
        profile.delta_pct,
        profile.rolling_mean,
        profile.rolling_std,
        profile.rolling_min,
        profile.rolling_max,
    )
    assert actual == pytest.approx((prior, current, delta_abs, delta_pct, mean, std, minimum, maximum), rel=0, abs=1e-6)
    assert profile.compare_to_date == date(2026, 3, 26)
    assert profile.history_points_used == points
    assert (profile.volatility_regime, profile.volatility_change_flag, profile.status) == (regime, flag, status)
    assert profile.status_reasons == reasons


@pytest.mark.parametrize("key", _ASSESSED_CASES)
def test_full_calendar_history(key):
    status, points, reasons = {
        "degraded-prior": ("DEGRADED", 60, ("DEGRADED_DATES:2026-03-26",)),
        "history-gap": ("PARTIAL", 57, ("MISSING_DATES:2026-02-18,2026-02-19,2026-02-20",)),
    }.get(key, ("OK", 60, ()))
    history = _history(build_case(key), RATES)
    assert (history.status, len(history.points), history.status_reasons) == (status, points, reasons)


@pytest.mark.parametrize("key", _ASSESSED_CASES)
def test_control_assessment(key):
    failed = key in ("failed", "flat-failed")
    assessment = _assessment(build_case(key), RATES)
    assert isinstance(assessment, IntegrityAssessment)
    assert assessment.trust_state is (TrustState.BLOCKED if failed else TrustState.TRUSTED)
    assert assessment.assessment_status == "OK"
    assert assessment.blocking_reason_codes == (("RECONCILIATION_FAIL",) if failed else ())
    assert assessment.cautionary_reason_codes == ()
    evidence = EvidenceRef(
        evidence_type="reconciliation_break",
        evidence_id="BRK-2026-03-27-DESK_RATES_MACRO",
        source_as_of_date=date(2026, 3, 27),
        snapshot_id="DEMO-2026-03-27",
    )
    assert tuple(check.check_type for check in assessment.check_results) == REQUIRED_CHECK_ORDER
    for position, check in enumerate(assessment.check_results):
        broken = failed and position == 3
        assert check.check_state == ("FAIL" if broken else "PASS")
        assert check.reason_codes == (("RECONCILIATION_FAIL",) if broken else ())
        assert check.evidence_refs == ((evidence,) if broken else ())


@pytest.mark.parametrize(("key", "target", "status_code"), [("missing-book", MISSING_BOOK, "MISSING_NODE"), ("blocked", RATES, "MISSING_SNAPSHOT")])
def test_unavailable_targets_return_typed_errors(key, target, status_code):
    case = build_case(key)
    assert case.candidate_targets[-1] == target
    for operation, result in (("get_risk_change_profile", _profile(case, target)), ("get_integrity_assessment", _assessment(case, target))):
        assert isinstance(result, ServiceError)
        assert (result.operation, result.status_code) == (operation, status_code)
    # History reports the same condition as a series status, not a service error.
    history = _history(case, target)
    assert (history.status, history.points) == (status_code, ())


def test_failed_controls_differ_only_in_version_and_final_reconciliation():
    clean = build_case("jump").controls.pack.model_dump(mode="json")
    failed = build_case("failed").controls.pack.model_dump(mode="json")
    position = REQUIRED_CHECK_ORDER.index("RECONCILIATION")
    assert failed["data_version"] != clean["data_version"]
    assert failed["snapshots"][-1]["rows"][position] != clean["snapshots"][-1]["rows"][position]
    failed["data_version"] = clean["data_version"]
    failed["snapshots"][-1]["rows"][position] = clean["snapshots"][-1]["rows"][position]
    assert failed == clean
    assert build_case("flat").controls.pack == build_case("jump").controls.pack
    assert build_case("flat-failed").controls.pack == build_case("failed").controls.pack


def test_corrected_pack_reuses_snapshot_ids_with_a_new_identity():
    original, revised = build_case("degraded-prior").risk.pack, build_case("corrected").risk.pack
    assert [s.snapshot_id for s in original.snapshots] == [s.snapshot_id for s in revised.snapshots]
    assert original.data_version != revised.data_version
    assert _digest(original) != _digest(revised)


def test_builder_does_not_read_default_fixture_packs(monkeypatch):
    def unavailable(*args, **kwargs):
        raise AssertionError("default fixture pack was loaded")

    monkeypatch.setattr(risk_loader, "load_risk_summary_fixture_pack", unavailable)
    monkeypatch.setattr(controls_loader, "load_controls_integrity_fixture_pack", unavailable)
    for default_index in (risk_loader.build_fixture_index, controls_loader.build_controls_integrity_fixture_index):
        with pytest.raises(AssertionError, match="default fixture pack"):
            default_index()
    for key in CASE_LABELS:
        build_case(key)


def test_builder_imports_and_clock_use_stay_within_the_contract():
    tree = ast.parse((_REPO_ROOT / "scripts/daily_var_fixtures.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module is not None
            imported.add(node.module)
    allowed_packages = ("src.modules.controls_integrity", "src.modules.risk_analytics", "src.shared")
    # Naming the standard modules also excludes random, os, time and network imports.
    assert {name for name in imported if not any(name == package or name.startswith(f"{package}.") for package in allowed_packages)} == {
        "__future__",
        "dataclasses",
        "datetime",
    }
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert attributes.isdisjoint({"today", "now", "utcnow"})
