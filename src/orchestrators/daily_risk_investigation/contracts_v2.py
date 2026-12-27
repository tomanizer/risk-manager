"""Typed results of the v2 daily run (PRD-5.1-v2 "Result contract")."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field, model_validator

from src.modules.controls_integrity import IntegrityAssessment, validate_assessment
from src.modules.risk_analytics import PROFILE_WINDOW_DAYS, RiskChangeProfile
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, RiskHistorySeries
from src.shared import ServiceError
from src.walkers.quant import QuantInterpretation
from src.walkers.time_series import TimeSeriesAssessment

from .orchestrator import (
    _READINESS_BLOCKING_STATUS_CODES,
    _build_handoff_entry,
    HandoffStatus,
    OutcomeKind,
    ReadinessState,
    TargetHandoffEntry,
    TargetInvestigationResult,
    TerminalRunStatus,
)
from .policy_v2 import DriverStatus, NextAction, RiskQuality, TargetOutcome, allow_analysis, driver_status, final_handoff, follow_up
from .replay_v2 import FrozenModel, ReplayManifest, RiskUnit

# The pattern engine matches `$` only at the very end, so a trailing newline is rejected.
_RUN_ID_PATTERN = r"^drun_[0-9a-f]{64}$"


class TargetResultV2(FrozenModel):
    """Evidence, control decision and follow-up action for one requested target.

    A target cannot be built if its outcome, routing or walker results contradict the
    evidence it carries. It does not check that the evidence has the requested scope,
    measure, date or snapshot, or the manifest's pack and walker versions, and it does
    not derive the recorded quality again. Those checks need the whole run (WI-5.1.8).
    """

    node_ref: NodeRef
    outcome: TargetOutcome
    quality: RiskQuality
    assessment: IntegrityAssessment | None = None
    control_handoff: TargetHandoffEntry | None = None
    service_error: ServiceError | None = None
    profile: RiskChangeProfile | None = None
    history: RiskHistorySeries | None = None
    quant_interpretation: QuantInterpretation | None = None
    quant_service_error: ServiceError | None = None
    time_series_assessment: TimeSeriesAssessment | None = None
    time_series_service_error: ServiceError | None = None
    handoff_status: HandoffStatus | None = None
    driver_status: DriverStatus
    next_action: NextAction

    @model_validator(mode="after")
    def validate_evidence(self) -> TargetResultV2:
        """Raise ValueError when this target contradicts its own evidence."""
        quant, series = self.quant_interpretation, self.time_series_assessment
        if (quant is not None and self.quant_service_error is not None) or (series is not None and self.time_series_service_error is not None):
            raise ValueError("a walker cannot return both a result and an error")

        control: HandoffStatus | None = None
        handoff: HandoffStatus | None = None
        if self.outcome in (TargetOutcome.EXCLUDED, TargetOutcome.SKIPPED):
            self._check_unselected()
        else:
            control = self._check_selected()
            handoff = final_handoff(control, self.quality, self.outcome == TargetOutcome.FAILED, quant, series)

        if self.handoff_status != handoff:
            raise ValueError("final handoff contradicts the target evidence")
        if self.driver_status != driver_status(quant, series):
            raise ValueError("driver status contradicts the walker results")
        if self.next_action != follow_up(self.outcome, control, self.quality, quant):
            raise ValueError("next action contradicts the target evidence")
        return self

    def _check_unselected(self) -> None:
        codes = {"MISSING_NODE"} if self.outcome == TargetOutcome.EXCLUDED else _READINESS_BLOCKING_STATUS_CODES
        if self.service_error is None or self.service_error.status_code not in codes:
            raise ValueError("an unselected target requires its blocking or missing-node service error")
        if self.quality != RiskQuality.UNAVAILABLE:
            raise ValueError("an unselected target requires unavailable quality")
        evidence = (self.assessment, self.control_handoff, self.profile, self.history)
        walkers = (self.quant_interpretation, self.quant_service_error, self.time_series_assessment, self.time_series_service_error)
        if any(item is not None for item in (*evidence, *walkers)):
            raise ValueError("unselected targets carry only their service error")

    def _check_selected(self) -> HandoffStatus:
        """Check a selected target up to its outcome and return its control handoff status."""
        quant, series = self.quant_interpretation, self.time_series_assessment
        if self.profile is None or self.history is None or self.control_handoff is None:
            raise ValueError("selected targets require a profile, history and control handoff")
        if self.quality == RiskQuality.UNAVAILABLE:
            raise ValueError("a selected target cannot have unavailable quality")
        if (self.assessment is None) == (self.service_error is None):
            raise ValueError("exactly one control assessment or control service error is required")
        if self.assessment is not None:
            validate_assessment(self.assessment)

        # Apply the unchanged v1 gate again and compare the whole entry.
        gate = TargetInvestigationResult(
            node_ref=self.node_ref,
            measure_type=self.profile.measure_type,
            outcome_kind=OutcomeKind.SERVICE_ERROR if self.assessment is None else OutcomeKind.ASSESSMENT,
            assessment=self.assessment,
            service_error=self.service_error,
        )
        if self.control_handoff != _build_handoff_entry(gate):
            raise ValueError("control handoff contradicts the control evidence")

        control = self.control_handoff.handoff_status
        quant_ran = quant is not None or self.quant_service_error is not None
        series_ran = series is not None or self.time_series_service_error is not None
        if allow_analysis(control, self.quality):
            if not (quant_ran and series_ran):
                raise ValueError("both analytical outcomes are required for an eligible target")
        elif quant_ran or series_ran:
            raise ValueError("an ineligible target cannot carry walker evidence")
        for interpretation in (quant, series):
            if interpretation is not None:
                if interpretation.risk_change_profile != self.profile:
                    raise ValueError("walker evidence must match the target profile")
                interpretation.validate_for_handoff()

        failed = any(error is not None for error in (self.service_error, self.quant_service_error, self.time_series_service_error))
        if failed != (self.outcome == TargetOutcome.FAILED):
            raise ValueError("target outcome must reflect service failures")
        return control


class DailyRunResultV2(FrozenModel):
    """One v2 daily run: the request, its pins and one result for each requested target.

    This type does not reject run-level contradictions: a wrong run ID, count, flag,
    status or timestamp, or targets that disagree with the request or with each other.
    Neither this type nor TargetResultV2 checks the scope, measure, date, snapshot or
    versions of target evidence. WI-5.1.8 adds these checks.
    """

    run_id: str = Field(pattern=_RUN_ID_PATTERN)
    as_of_date: date
    snapshot_id: str
    measure_type: MeasureType
    candidate_targets: tuple[NodeRef, ...] = Field(min_length=1)
    unit: RiskUnit
    supersedes_run_id: str | None = Field(pattern=_RUN_ID_PATTERN, strict=True)
    manifest: ReplayManifest
    profile_dates: tuple[date, ...] = Field(max_length=PROFILE_WINDOW_DAYS)
    readiness_state: ReadinessState
    readiness_reason_codes: tuple[str, ...]
    targets: tuple[TargetResultV2, ...]
    assessed_count: int = Field(strict=True)
    terminal_status: TerminalRunStatus
    partial: bool = Field(strict=True)
    degraded: bool = Field(strict=True)
    orchestrator_version: str
    generated_at: datetime
