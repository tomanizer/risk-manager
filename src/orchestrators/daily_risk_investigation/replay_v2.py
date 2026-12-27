"""Input pins and run identity for the v2 daily run (PRD-5.1-v2 "Run identity")."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from src.modules.controls_integrity import ControlsIntegrityFixturePack
from src.modules.risk_analytics.contracts import MeasureType, NodeRef
from src.modules.risk_analytics.fixtures import RiskSummaryFixturePack
from src.walkers.quant import QUANT_WALKER_VERSION
from src.walkers.time_series import WALKER_VERSION as TIME_SERIES_VERSION

ORCHESTRATOR_VERSION = "2.0.0"
Version = Annotated[str, Field(pattern=r"\S")]


class RiskUnit(StrEnum):
    """Unit declared by the caller. It is recorded, never checked or converted."""

    FIXTURE_UNITS = "FIXTURE_UNITS"
    GBP_MILLIONS = "GBP_MILLIONS"


class FrozenModel(BaseModel):
    """Base of every v2 model."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class PackPin(FrozenModel):
    """Identity of one complete source pack."""

    data_version: Version
    service_version: Version
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReplayManifest(FrozenModel):
    """Pinned inputs and versions. Any nonblank version is a valid record, including an older one."""

    risk: PackPin
    controls: PackPin
    quant_version: Version
    time_series_version: Version
    orchestrator_version: Version


def canonical_json(value: object) -> bytes:
    """Encode JSON-mode data in the one byte form used for digests. Raises ValueError on a non-finite number."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def pack_digest(pack: RiskSummaryFixturePack | ControlsIntegrityFixturePack) -> str:
    """Hash the complete pack, including dates and rows that the run does not read."""
    return hashlib.sha256(canonical_json(pack.model_dump(mode="json"))).hexdigest()


def _pin(pack: RiskSummaryFixturePack | ControlsIntegrityFixturePack) -> PackPin:
    return PackPin(data_version=pack.data_version, service_version=pack.service_version, sha256=pack_digest(pack))


def pin_inputs(risk: RiskSummaryFixturePack, controls: ControlsIntegrityFixturePack) -> ReplayManifest:
    """Pin both validated packs and all three versions, whether or not a walker runs."""
    return ReplayManifest(
        risk=_pin(risk),
        controls=_pin(controls),
        quant_version=QUANT_WALKER_VERSION,
        time_series_version=TIME_SERIES_VERSION,
        orchestrator_version=ORCHESTRATOR_VERSION,
    )


def derive_run_id(
    as_of_date: date,
    snapshot_id: str,
    candidate_targets: tuple[NodeRef, ...],
    measure_type: MeasureType,
    unit: RiskUnit,
    supersedes_run_id: str | None,
    manifest: ReplayManifest,
) -> str:
    """Derive the run ID from the request and manifest. Equal inputs always give the same ID."""
    identity = {
        "as_of_date": as_of_date.isoformat(),
        "snapshot_id": snapshot_id,
        "candidate_targets": [node.model_dump(mode="json") for node in candidate_targets],
        "measure_type": measure_type.value,
        "unit": unit.value,
        "supersedes_run_id": supersedes_run_id,
        "manifest": manifest.model_dump(mode="json"),
    }
    return "drun_" + hashlib.sha256(canonical_json(identity)).hexdigest()
