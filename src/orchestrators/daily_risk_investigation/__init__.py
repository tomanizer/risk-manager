"""Daily Risk Investigation Orchestrator package (PRD-5.1).

v1 public surface:
- start_daily_run       — entry point (stage execution in WI-5.1.2)
- DailyRunResult        — canonical run-level state object
- TargetInvestigationResult — per-target investigation result
- TargetHandoffEntry    — per-target handoff entry
- HandoffStatus         — five-value challenge-gate enum
- TerminalRunStatus     — five-value terminal run status enum
- ReadinessState        — two-value readiness gate enum
- OutcomeKind           — two-value per-target discriminator enum

v2 public surface:
- start_daily_run_v2    — daily investigation with pinned controls and risk evidence
- DailyRunResultV2      — run result validated on construction and JSON reload
- TargetResultV2        — evidence, decisions and action for a requested target
- ReplayManifest        — source packs and versions used by the run
- PackPin               — version and digest of one pack
- RiskUnit              — unit declared by the caller
- RiskQuality           — quality of a comparison
- TargetOutcome         — outcome of the investigation for one target
- DriverStatus          — whether both interpretations are available
- NextAction            — follow-up action for the reviewer
"""

from .contracts_v2 import DailyRunResultV2, TargetResultV2
from .orchestrator import (
    DailyRunResult,
    HandoffStatus,
    OutcomeKind,
    ReadinessState,
    TargetHandoffEntry,
    TargetInvestigationResult,
    TerminalRunStatus,
    start_daily_run,
)
from .policy_v2 import DriverStatus, NextAction, RiskQuality, TargetOutcome
from .replay_v2 import PackPin, ReplayManifest, RiskUnit
from .v2 import start_daily_run_v2

__all__ = [
    "DailyRunResult",
    "DailyRunResultV2",
    "DriverStatus",
    "HandoffStatus",
    "NextAction",
    "OutcomeKind",
    "PackPin",
    "ReadinessState",
    "ReplayManifest",
    "RiskQuality",
    "RiskUnit",
    "TargetHandoffEntry",
    "TargetInvestigationResult",
    "TargetOutcome",
    "TargetResultV2",
    "TerminalRunStatus",
    "start_daily_run",
    "start_daily_run_v2",
]
