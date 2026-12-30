"""Rebuild the fixed solo-1 exercise with the public daily VaR workflow."""

from __future__ import annotations

import argparse
import base64
import json
from collections.abc import Iterator
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.modules.controls_integrity import (
    REQUIRED_CHECK_ORDER,
    CheckState,
    CheckType,
    ControlsIntegrityFixturePack,
    ControlsIntegrityFixtureSnapshot,
    NormalizedControlRecord,
    ReasonCode,
)
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef, SummaryStatus
from src.modules.risk_analytics.fixtures import FixtureRow, FixtureSnapshot, RiskSummaryFixturePack
from src.orchestrators import daily_risk_investigation as api
from src.shared import EvidenceRef

HERE = Path(__file__).resolve().parent
PILOT = HERE / "Pilot.html"
# Provenance of the exercise. Its bytes can be reproduced without a Git checkout.
REVISION = "d6e2aed1f01b46307f253e32cbd25969c193f6e6"
PACKET_SHA256 = "d8aae16714dd8e8f26943fc1e2984b22d33722f2f2b94fa81ed950066e4230ca"
PILOT_SHA256 = "ac0e1c0d2bea0e547c54ceb406793e690ab36bf4fc0959fbb6eb6787c24de9f5"
DESK = NodeRef(
    hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
    legal_entity_id="LE-SYN-01",
    node_level=NodeLevel.DESK,
    node_id="DESK_SYN_CURVE",
    node_name="Sterling Curve",
)
MEASURE = MeasureType.VAR_1D_99
UNIT = api.RiskUnit.GBP_MILLIONS


def snapshot(day: str, value: float, status: SummaryStatus = SummaryStatus.OK, *, revision: int = 1) -> FixtureSnapshot:
    row = FixtureRow(node_ref=DESK, measure_type=MEASURE, value=value, status=status)
    return FixtureSnapshot(snapshot_id=f"SYN-{day}-R{revision}", as_of_date=date.fromisoformat(day), is_degraded=False, rows=(row,))


def control_rows(release: dict, latest: FixtureSnapshot) -> Iterator[NormalizedControlRecord]:
    for kind in REQUIRED_CHECK_ORDER:
        if kind == release.get("missing_check"):
            continue
        state, reasons, evidence, flag = CheckState.PASS, (), (), False
        if kind == CheckType.RECONCILIATION and "reconciliation" in release:
            check = release["reconciliation"]
            state = CheckState(check["state"])
            reasons = (ReasonCode(check["reason"]),)
            flag = check["is_row_degraded"]
            evidence = (
                EvidenceRef(
                    evidence_type="reconciliation_break",
                    evidence_id=check["evidence_id"],
                    source_as_of_date=latest.as_of_date,
                    snapshot_id=latest.snapshot_id,
                ),
            )
        yield NormalizedControlRecord(
            node_ref=DESK,
            measure_type=MEASURE,
            as_of_date=latest.as_of_date,
            snapshot_id=latest.snapshot_id,
            check_type=kind,
            check_state=state,
            reason_codes=reasons,
            evidence_refs=evidence,
            is_row_degraded=flag,
        )


def releases() -> Iterator[tuple[dict, RiskSummaryFixturePack, ControlsIntegrityFixturePack]]:
    """Freeze each pair of packs before the next morning can change its history."""
    data = json.loads((HERE / "scenarios.json").read_bytes())
    warm_up = {d: snapshot(d, v) for d, v in sorted(data["warm_up"].items())}
    series = {d: snapshot(d, v) for d, v in sorted(data["initial"].items())}
    for release in data["releases"]:
        history = warm_up if release["id"] == "W" else series
        if "verified_close" in release:
            day = release["verified_close"]
            history[day] = snapshot(day, history[day].rows[0].value, revision=2)
        close = release["close"]
        latest = snapshot(close, release["value"], SummaryStatus(release.get("status", "OK")), revision=2 if "supersedes" in release else 1)
        history[close] = latest
        risk = RiskSummaryFixturePack(
            service_version="risk-summary-fixture-pack-v1",
            data_version=f"solo-1-gbp-millions-{latest.snapshot_id}",
            calendar=tuple(s.as_of_date for s in history.values()),
            snapshots=tuple(history.values()),
        )
        checks = ControlsIntegrityFixtureSnapshot(
            snapshot_id=latest.snapshot_id, as_of_date=latest.as_of_date, rows=tuple(control_rows(release, latest))
        )
        controls = ControlsIntegrityFixturePack(
            service_version="controls-integrity-fixture-pack-v1",
            data_version=f"solo-1-controls-{latest.snapshot_id}",
            calendar=risk.calendar,
            calendar_basis="Sterling Curve synthetic close dates through the pinned release",
            snapshots=(checks,),
        )
        yield release, risk, controls


def source_view(release: dict, risk: RiskSummaryFixturePack, controls: ControlsIntegrityFixturePack) -> dict:
    """Only the human sees the dated notes and release clock."""
    morning = release["morning"]
    correction = "supersedes" in release
    cutoff = f"{morning}T08:00:00Z"
    view = []
    for item in risk.snapshots[-60:]:
        (row,) = item.rows
        view.append(dict(date=item.as_of_date.isoformat(), snapshot_id=item.snapshot_id, value=row.value, status=row.status.value))
    (checks,) = controls.snapshots
    return dict(
        as_of=checks.as_of_date.isoformat(),
        published=f"{morning}T09:10:00Z" if correction else f"{morning}T07:40:00Z",
        controls_published=f"{morning}T09:15:00Z" if correction else f"{morning}T07:50:00Z",
        cutoff=cutoff,
        review_at=f"{morning}T09:30:00Z" if correction else cutoff,
        snapshot_id=checks.snapshot_id,
        node=DESK.model_dump(mode="json"),
        measure_type=MEASURE.value,
        unit=UNIT.value,
        history=view,
        checks=[r.model_dump(mode="json") for r in checks.rows],
        notes=release["notes"],
    )


def encode(value: dict, *, sort: bool = False) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=sort, separators=(",", ":"), allow_nan=False).encode("utf-8")


def build_packet() -> bytes:
    """Keep the original packet order and every saved result, including the superseded one."""
    items = []
    run_ids = {}
    for release, risk, controls in releases():
        current = risk.snapshots[-1]
        run = api.start_daily_run_v2(
            current.as_of_date,
            current.snapshot_id,
            (DESK,),
            MEASURE,
            risk_fixture_index=risk.build_index(),
            controls_fixture_index=controls.build_index(),
            unit=UNIT,
            supersedes_run_id=run_ids[release["supersedes"]] if "supersedes" in release else None,
        )
        run_ids[release["id"]] = run.run_id
        items.append(dict(id=release["id"], source=source_view(release, risk, controls), run=json.loads(run.model_dump_json())))
    return encode(dict(revision=REVISION, version="solo-1", check_order=list(REQUIRED_CHECK_ORDER), cases=items[:-1], correction=items[-1]))


def render(packet: bytes) -> bytes:
    """Preserve the sorted payload used to identify compatible local backups."""
    payload = encode(json.loads(packet), sort=True)
    source = (HERE / "sheet.js").read_text(encoding="utf-8")
    script = source.replace("__PACKET__", base64.b64encode(payload).decode("ascii")).replace("__DIGEST__", sha256(payload).hexdigest())
    template = (HERE / "sheet.html").read_text(encoding="utf-8")
    style = (HERE / "sheet.css").read_text(encoding="utf-8")
    return template.replace("/*STYLES*/", style).replace("/*SCRIPT*/", script).encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the worksheet without writing any files")
    args = parser.parse_args()
    packet = build_packet()
    if sha256(packet).hexdigest() != PACKET_SHA256:
        raise SystemExit("The case packet differs from the solo-1 baseline. Check the inputs and v2 results.")
    worksheet = render(packet)
    if sha256(worksheet).hexdigest() != PILOT_SHA256:
        raise SystemExit("The rendered worksheet differs from the solo-1 baseline. Check the templates.")
    if args.check:
        if not PILOT.is_file() or PILOT.read_bytes() != worksheet:
            raise SystemExit("Pilot.html is missing or differs from the rebuilt worksheet.")
    else:
        PILOT.write_bytes(worksheet)
    print(f"solo-1 packet SHA-256 {PACKET_SHA256}\nPilot.html SHA-256 {PILOT_SHA256}")


if __name__ == "__main__":
    main()
