"""Pinned synthetic inputs for the daily VaR demonstration, in GBP millions.

The numbers are reported levels. No portfolio pricing, control assessment or
classification happens here. The sparse service fixtures remain independent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from src.modules.controls_integrity.contracts import REQUIRED_CHECK_ORDER, CheckState, CheckType, NormalizedControlRecord, ReasonCode
from src.modules.controls_integrity.fixtures import ControlsIntegrityFixtureIndex, ControlsIntegrityFixturePack, ControlsIntegrityFixtureSnapshot
from src.modules.risk_analytics.contracts import HierarchyScope, MeasureType, NodeLevel, NodeRef, SummaryStatus
from src.modules.risk_analytics.fixtures import FixtureIndex, FixtureRow, FixtureSnapshot, RiskSummaryFixturePack
from src.shared import EvidenceRef

CALENDAR = tuple(date(2026, 1, 5) + timedelta(weeks=week, days=day) for week in range(12) for day in range(5))
MEASURE = MeasureType.VAR_1D_99
RATES = NodeRef(
    hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
    legal_entity_id="LE-UK-BANK",
    node_level=NodeLevel.DESK,
    node_id="DESK_RATES_MACRO",
    node_name="Rates Macro",
)
MISSING_BOOK = NodeRef(
    hierarchy_scope=HierarchyScope.LEGAL_ENTITY,
    legal_entity_id="LE-UK-BANK",
    node_level=NodeLevel.BOOK,
    node_id="BOOK_UK_SWAPS",
    node_name="UK Swaps",
)

# One row per synthetic week. Matched cases differ in the last observation
# or a single check. Explicit paths keep replay independent of random libraries.
# fmt: off
_JUMP = (
    96.8, 97.4, 97.1, 98.2, 99.3,
    98.7, 98.5, 99.2, 100.1, 99.8,
    99.1, 98.4, 98.9, 97.3, 96.5,
    95.7, 96.2, 97.1, 97.7, 97.2,
    98.5, 99.6, 100.4, 99.5, 100.8,
    101.1, 101.7, 102.3, 101.2, 100.9,
    99.7, 100.3, 98.9, 99.5, 98.4,
    97.9, 97.5, 97.8, 98.6, 99.2,
    98.8, 100.1, 101.2, 100.4, 101.9,
    102.2, 101.3, 100.7, 101.5, 100.2,
    99.3, 98.2, 97.1, 98.8, 100.5,
    102.1, 101.3, 99.2, 100.0, 120.0,
)
_UNSTABLE = (
    87.2, 86.3, 89.1, 88.4, 91.5,
    94.2, 97.3, 95.1, 101.0, 109.6,
    114.2, 123.0, 128.7, 126.8, 130.5,
    123.9, 119.4, 120.1, 108.7, 103.0,
    101.4, 98.8, 88.3, 82.7, 80.5,
    76.4, 78.3, 72.2, 75.4, 76.5,
    85.3, 87.9, 94.2, 93.4, 97.1,
    96.8, 100.3, 118.2, 121.4, 120.0,
    124.3, 131.0, 129.2, 126.5, 119.8,
    115.3, 111.7, 107.2, 114.6, 111.5,
    101.7, 90.2, 88.0, 85.9, 79.4,
    81.1, 86.7, 95.4, 100.0, 101.0,
)
# fmt: on

CASE_LABELS = {
    "jump": "Daily increase",
    "flat": "Unchanged VaR",
    "unstable": "Small move, wide dispersion",
    "failed": "Reconciliation break",
    "flat-failed": "Break on a flat day",
    "degraded-prior": "Questionable prior",
    "corrected": "Corrected comparison",
    "history-gap": "Gap in history",
    "missing-book": "Missing book",
    "blocked": "Missing snapshot",
}


@dataclass(frozen=True, slots=True)
class DailyVarCase:
    risk: FixtureIndex
    controls: ControlsIntegrityFixtureIndex
    snapshot_id: str
    candidate_targets: tuple[NodeRef, ...]
    supersedes: str | None = None
    as_of_date: date = CALENDAR[-1]
    measure_type: MeasureType = MEASURE


def _risk_pack(case: str) -> RiskSummaryFixturePack:
    values = _JUMP
    version = "jump-v1"
    if case in ("flat", "flat-failed"):
        values = _JUMP[:-1] + (100.0,)
        version = "flat-v1"
    elif case == "unstable":
        values = _UNSTABLE
        version = "unstable-v1"
    elif case == "degraded-prior":
        values = _JUMP[:-2] + (96.8, 120.0)
        version = "revision-v1"
    elif case == "corrected":
        version = "revision-v2"
    elif case == "history-gap":
        version = "gap-v1"

    snapshots = []
    for day, value in zip(CALENDAR, values, strict=True):
        degraded = case == "degraded-prior" and day == CALENDAR[-2]
        gap = case == "history-gap" and day in CALENDAR[32:35]
        row = FixtureRow(node_ref=RATES, measure_type=MEASURE, value=value, status=SummaryStatus.DEGRADED if degraded else SummaryStatus.OK)
        snapshots.append(FixtureSnapshot(snapshot_id=f"DEMO-{day}", as_of_date=day, is_degraded=False, rows=() if gap else (row,)))
    return RiskSummaryFixturePack(
        service_version="risk-summary-fixture-pack-v1", data_version=f"demo-gbp-millions-{version}", calendar=CALENDAR, snapshots=tuple(snapshots)
    )


def _check(snapshot: FixtureSnapshot, check_type: CheckType, failed: bool) -> NormalizedControlRecord:
    broken = failed and snapshot.as_of_date == CALENDAR[-1] and check_type == CheckType.RECONCILIATION
    evidence: tuple[EvidenceRef, ...] = ()
    if broken:
        evidence = (
            EvidenceRef(
                evidence_type="reconciliation_break",
                evidence_id=f"BRK-{snapshot.as_of_date}-{RATES.node_id}",
                source_as_of_date=snapshot.as_of_date,
                snapshot_id=snapshot.snapshot_id,
            ),
        )
    return NormalizedControlRecord(
        node_ref=RATES,
        measure_type=MEASURE,
        snapshot_id=snapshot.snapshot_id,
        as_of_date=snapshot.as_of_date,
        check_type=check_type,
        check_state=CheckState.FAIL if broken else CheckState.PASS,
        reason_codes=(ReasonCode.RECONCILIATION_FAIL,) if broken else (),
        evidence_refs=evidence,
    )


def build_case(case: str = "jump") -> DailyVarCase:
    """Build fresh indexes over both packs, independent of default fixtures and environment."""
    if case not in CASE_LABELS:
        raise ValueError(f"Unknown daily VaR case {case!r}")
    risk = _risk_pack(case)
    failed = case in ("failed", "flat-failed")
    control_version = "failed" if failed else "gap" if case == "history-gap" else "clean"
    controls = ControlsIntegrityFixturePack(
        service_version="controls-integrity-fixture-pack-v1",
        data_version=f"demo-controls-{control_version}-v1",
        calendar=risk.calendar,
        calendar_basis="Synthetic weekdays from 2026-01-05 to 2026-03-27 inclusive",
        snapshots=tuple(
            ControlsIntegrityFixtureSnapshot(
                snapshot_id=snapshot.snapshot_id,
                as_of_date=snapshot.as_of_date,
                rows=tuple(_check(snapshot, check, failed) for check in REQUIRED_CHECK_ORDER) if snapshot.rows else (),
            )
            for snapshot in risk.snapshots
        ),
    )
    return DailyVarCase(
        risk=risk.build_index(),
        controls=controls.build_index(),
        snapshot_id="DEMO-UNAVAILABLE" if case == "blocked" else risk.snapshots[-1].snapshot_id,
        candidate_targets=(RATES, MISSING_BOOK) if case == "missing-book" else (RATES,),
        supersedes="degraded-prior" if case == "corrected" else None,
    )
