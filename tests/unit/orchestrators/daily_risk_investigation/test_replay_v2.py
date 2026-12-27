"""Run identity and manifest rules (PRD-5.1-v2 "Run identity")."""

from __future__ import annotations

from datetime import date
import hashlib
import json

import pytest
from pydantic import ValidationError

from scripts.daily_var_fixtures import CALENDAR, MEASURE, MISSING_BOOK, RATES, build_case
from src.modules.controls_integrity import ControlsIntegrityFixturePack
from src.modules.risk_analytics.contracts import MeasureType
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack
from src.orchestrators.daily_risk_investigation import replay_v2
from src.orchestrators.daily_risk_investigation.replay_v2 import (
    PackPin,
    ReplayManifest,
    RiskUnit,
    canonical_json,
    derive_run_id,
    pack_digest,
    pin_inputs,
)
from src.walkers.quant import QUANT_WALKER_VERSION
from src.walkers.time_series import WALKER_VERSION

DIGEST = "a" * 64


def _manifest(**changes: object) -> ReplayManifest:
    pin = {"data_version": "d", "service_version": "s", "sha256": DIGEST}
    fields = {"risk": pin, "controls": pin, "quant_version": "q", "time_series_version": "t", "orchestrator_version": "2.0.0"}
    return ReplayManifest.model_validate({**fields, **changes})


def _run_id(**changes: object) -> str:
    request = {
        "as_of_date": CALENDAR[-1],
        "snapshot_id": "DEMO-2026-03-27",
        "candidate_targets": (RATES, MISSING_BOOK),
        "measure_type": MEASURE,
        "unit": RiskUnit.GBP_MILLIONS,
        "supersedes_run_id": None,
        "manifest": _manifest(),
    }
    return derive_run_id(**{**request, **changes})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("case", "side", "expected"),
    [
        ("jump", "risk", "93572059b962cc470c16613d750d66bf5da07138e08b1a320816b98651cd157c"),
        ("flat", "risk", "02cbc67ee863bf13275eeb63f3277ecaa813d561ef84446b1922accbb76cd7b5"),
        ("unstable", "risk", "e24fe32a8c605a72ac17ea934a0bcba3a3804b4ca3ce6947292017712e85a90a"),
        ("degraded-prior", "risk", "b31e3c95afd47259ea509cb5b78beb22b332236b69f68efaa9ad31fc41d47522"),
        ("corrected", "risk", "c3b2fff1f0b241a839d9f1470ccb87887a93194060986c87fe777ed69dcdd912"),
        ("history-gap", "risk", "52c022e9e8d20abb3d84e02ed27f239339cf604cb4540bf84c2ad9dcd63373b8"),
        ("jump", "controls", "ddb727e61eb1ec6b5be10028a9eaf180adcaf6f3d3536fb68dbb5e7d64cf53e3"),
        ("failed", "controls", "94c1ed149cb82c0c54acab8d0dc8b8611b8eb84f79e3f446ffe82a697b77b0f3"),
        ("history-gap", "controls", "53fc3affb2aa12d5545f0146fb1d6cceda38cdf5a47426fca400c63da3c77462"),
    ],
)
def test_digest_matches_the_pinned_fixture_digests(case: str, side: str, expected: str) -> None:
    built = build_case(case)
    pack = getattr(built, side).pack
    pin = getattr(pin_inputs(built.risk.pack, built.controls.pack), side)
    assert pack_digest(pack) == expected
    assert pin == PackPin(data_version=pack.data_version, service_version=pack.service_version, sha256=expected)


def test_canonical_json_rejects_non_finite_numbers_and_keeps_non_ascii() -> None:
    assert canonical_json({"b": ["é", 1.0], "a": None}) == '{"a":null,"b":["é",1.0]}'.encode()
    for value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="not JSON compliant"):
            canonical_json({"value": value})


def test_manifest_records_versions_from_the_walker_exports(monkeypatch: pytest.MonkeyPatch) -> None:
    case = build_case()
    manifest = pin_inputs(case.risk.pack, case.controls.pack)
    assert (manifest.quant_version, manifest.time_series_version) == (QUANT_WALKER_VERSION, WALKER_VERSION)
    assert manifest.orchestrator_version == "2.0.0"

    monkeypatch.setattr(replay_v2, "QUANT_WALKER_VERSION", "quant-next")
    monkeypatch.setattr(replay_v2, "TIME_SERIES_VERSION", "series-next")
    upgraded = pin_inputs(case.risk.pack, case.controls.pack)
    assert (upgraded.quant_version, upgraded.time_series_version) == ("quant-next", "series-next")


def test_manifest_rejects_blank_versions_and_bad_digests() -> None:
    for name in ("quant_version", "time_series_version", "orchestrator_version"):
        for blank in ("", " \t\n"):
            with pytest.raises(ValidationError, match=name):
                _manifest(**{name: blank})
    good = {"data_version": "d", "service_version": "s", "sha256": DIGEST}
    PackPin.model_validate(good)
    for name in ("data_version", "service_version"):
        with pytest.raises(ValidationError, match=name):
            PackPin.model_validate({**good, name: " "})
    for digest in ("", "a" * 63, "a" * 65, "A" * 64, "g" * 64, DIGEST + "\n", "x" + DIGEST):
        with pytest.raises(ValidationError, match="sha256"):
            PackPin.model_validate({**good, "sha256": digest})


def test_manifest_accepts_another_nonblank_walker_version() -> None:
    manifest = _manifest(quant_version="v1.9.0", time_series_version="time_series-v0.9.0")
    assert ReplayManifest.model_validate_json(manifest.model_dump_json()) == manifest
    assert manifest.quant_version != QUANT_WALKER_VERSION
    assert manifest.time_series_version != WALKER_VERSION


def test_run_id_matches_an_independent_calculation() -> None:
    renamed = RATES.model_copy(update={"node_name": "Taux Société"})
    expected = {
        "as_of_date": "2026-03-27",
        "snapshot_id": "DEMO-2026-03-27",
        "candidate_targets": [
            {
                "hierarchy_scope": "LEGAL_ENTITY",
                "legal_entity_id": "LE-UK-BANK",
                "node_level": "DESK",
                "node_id": "DESK_RATES_MACRO",
                "node_name": "Taux Société",
            }
        ],
        "measure_type": "VAR_1D_99",
        "unit": "GBP_MILLIONS",
        "supersedes_run_id": "drun_" + "b" * 64,
        "manifest": {
            "risk": {"data_version": "d", "service_version": "s", "sha256": DIGEST},
            "controls": {"data_version": "d", "service_version": "s", "sha256": DIGEST},
            "quant_version": "q",
            "time_series_version": "t",
            "orchestrator_version": "2.0.0",
        },
    }
    payload = json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    actual = _run_id(candidate_targets=(renamed,), supersedes_run_id="drun_" + "b" * 64)
    assert actual == "drun_" + hashlib.sha256(payload).hexdigest()
    assert actual == _run_id(candidate_targets=(renamed,), supersedes_run_id="drun_" + "b" * 64)


def test_run_id_changes_with_each_request_field() -> None:
    ids = [
        _run_id(),
        _run_id(as_of_date=date(2026, 3, 26)),
        _run_id(snapshot_id="DEMO-2026-03-26"),
        _run_id(measure_type=MeasureType.ES_97_5),
        _run_id(unit=RiskUnit.FIXTURE_UNITS),
        _run_id(supersedes_run_id="drun_" + "b" * 64),
        _run_id(candidate_targets=(RATES,)),
        _run_id(candidate_targets=(MISSING_BOOK, RATES)),
        _run_id(candidate_targets=(RATES, MISSING_BOOK, RATES)),
        _run_id(candidate_targets=(RATES.model_copy(update={"node_name": "Rates"}), MISSING_BOOK)),
    ]
    assert len(set(ids)) == len(ids)


def test_run_id_changes_with_pack_content_versions_and_calendar() -> None:
    case = build_case("failed")

    def changed(side: str, edit: object) -> str:
        packs = {"risk": case.risk.pack.model_dump(), "controls": case.controls.pack.model_dump()}
        edit(packs[side])  # type: ignore[operator]
        risk = RiskSummaryFixturePack.model_validate(packs["risk"])
        controls = ControlsIntegrityFixturePack.model_validate(packs["controls"])
        return _run_id(manifest=pin_inputs(risk, controls))

    def set_field(name: str, value: object) -> object:
        return lambda pack: pack.update({name: value})

    manifest = pin_inputs(case.risk.pack, case.controls.pack)
    ids = [_run_id(manifest=manifest)]
    for side in ("risk", "controls"):
        ids += [changed(side, set_field(name, "other")) for name in ("data_version", "service_version")]
        # An unread date before the first snapshot still belongs to the pack.
        ids.append(changed(side, set_field("calendar", (date(2026, 1, 2), *CALENDAR))))
    # The first day is outside both the current and the prior date.
    ids.append(changed("risk", lambda pack: pack["snapshots"][0]["rows"][0].update(value=1.0)))
    ids.append(changed("controls", lambda pack: pack["snapshots"][-1]["rows"][3]["evidence_refs"][0].update(evidence_id="amended")))
    ids.append(changed("controls", set_field("calendar_basis", "Other basis")))
    for name in ("quant_version", "time_series_version", "orchestrator_version"):
        ids.append(_run_id(manifest=manifest.model_copy(update={name: "other"})))
    assert len(set(ids)) == len(ids)
