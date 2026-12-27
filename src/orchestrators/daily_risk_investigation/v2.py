"""The live v2 daily run (PRD-5.1-v2 "Entry point and request" and "Routing and trust gate").

This module checks the request, retrieves pinned evidence and calls the walkers in
order. The routing rules are in ``policy_v2`` and the run identity is in ``replay_v2``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from src.modules.controls_integrity import (
    ControlsIntegrityFixtureIndex,
    ControlsIntegrityFixturePack,
    IntegrityAssessment,
    load_controls_integrity_fixture_pack,
    validate_assessment,
)
from src.modules.risk_analytics import (
    RiskChangeProfile,
    get_profile_dates,
    get_risk_change_profile,
    get_risk_history,
    get_risk_summary,
    validate_profile_history,
)
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, RiskHistorySeries, RiskSummary
from src.modules.risk_analytics.fixtures import FixtureIndex, RiskSummaryFixturePack, load_risk_summary_fixture_pack
from src.shared import ServiceError
from src.shared.telemetry import canonical_terminal_run_status_status, emit_operation, timer_start
from src.walkers.data_controller import assess_integrity
from src.walkers.quant import QuantInterpretation, summarize_change
from src.walkers.time_series import TimeSeriesAssessment, assess_time_series

from .contracts_v2 import _RUN_ID_PATTERN, DailyRunResultV2, TargetResultV2
from .orchestrator import (
    _READINESS_BLOCKING_STATUS_CODES,
    _READINESS_CANARY_MISSING_NODE_REASON,
    _build_handoff_entry,
    OutcomeKind,
    ReadinessState,
    TargetHandoffEntry,
    TargetInvestigationResult,
)
from .policy_v2 import (
    RiskQuality,
    TargetOutcome,
    allow_analysis,
    comparison_quality,
    driver_status,
    final_handoff,
    follow_up,
    generated_at,
    is_degraded,
    is_partial,
    terminal_status,
)
from .replay_v2 import RiskUnit, derive_run_id, pin_inputs


@dataclass(frozen=True, slots=True)
class _GatedTarget:
    """A selected target after its control gate and fact checks, before any interpretation."""

    summary: RiskSummary
    control: TargetInvestigationResult
    handoff: TargetHandoffEntry
    history: RiskHistorySeries
    eligible: bool


def _check_request(
    as_of_date: date,
    snapshot_id: str,
    candidate_targets: tuple[NodeRef, ...],
    measure_type: MeasureType,
    unit: RiskUnit,
    supersedes_run_id: str | None,
) -> None:
    """Raise ValueError for an invalid request, before any pack is read."""
    # A datetime is also a date, but it would give a different run ID.
    if type(as_of_date) is not date:
        raise ValueError("as_of_date must be a date")
    if not isinstance(snapshot_id, str) or not snapshot_id.strip():
        raise ValueError("snapshot_id must be a nonblank string")
    if not isinstance(candidate_targets, tuple) or not candidate_targets or not all(isinstance(node, NodeRef) for node in candidate_targets):
        raise ValueError("candidate_targets must be a nonempty tuple of NodeRef values")
    # An unchecked copy can hold values that NodeRef rejects or changes.
    if any(NodeRef.model_validate(vars(node), strict=True) != node for node in candidate_targets):
        raise ValueError("candidate_targets must be valid NodeRef values")
    if not isinstance(measure_type, MeasureType):
        raise ValueError("measure_type must be a MeasureType")
    if not isinstance(unit, RiskUnit):
        raise ValueError("unit must be a RiskUnit")
    if supersedes_run_id is not None and (not isinstance(supersedes_run_id, str) or not re.fullmatch(_RUN_ID_PATTERN, supersedes_run_id)):
        raise ValueError("supersedes_run_id must be null or a complete run ID")


def _pinned_indexes(
    risk_index: FixtureIndex | None, controls_index: ControlsIntegrityFixtureIndex | None
) -> tuple[FixtureIndex, ControlsIntegrityFixtureIndex]:
    """Rebuild both indexes from their complete packs.

    The lookups on a supplied index can be changed, so only its pack is used. Building
    an index validates the pack and raises ValueError when it is malformed.
    """
    if risk_index is not None and not (isinstance(risk_index, FixtureIndex) and isinstance(risk_index.pack, RiskSummaryFixturePack)):
        raise ValueError("risk_fixture_index must be a FixtureIndex over a risk pack")
    if controls_index is not None and not (
        isinstance(controls_index, ControlsIntegrityFixtureIndex) and isinstance(controls_index.pack, ControlsIntegrityFixturePack)
    ):
        raise ValueError("controls_fixture_index must be a ControlsIntegrityFixtureIndex over a controls pack")
    risk_pack = load_risk_summary_fixture_pack() if risk_index is None else risk_index.pack
    controls_pack = load_controls_integrity_fixture_pack() if controls_index is None else controls_index.pack
    return risk_pack.build_index(), controls_pack.build_index()


def _check_assessment(assessment: IntegrityAssessment, summary: RiskSummary, controls: ControlsIntegrityFixtureIndex) -> None:
    """Raise ValueError unless a returned assessment is valid, for this target and consistent with the pinned controls."""
    # The v1 gate and validate_assessment both assume a contract-valid assessment, which an unchecked copy may not be.
    try:
        source = assessment.model_dump(warnings="error")
    except TypeError as error:
        # Dumping a set of models fails on unhashable dicts before validation starts.
        raise ValueError("control assessment contains an invalid container") from error
    if IntegrityAssessment.model_validate(source, strict=True) != assessment:
        raise ValueError("control assessment changes under validation")
    if (assessment.node_ref, assessment.measure_type, assessment.as_of_date, assessment.snapshot_id) != (
        summary.node_ref,
        summary.measure_type,
        summary.as_of_date,
        summary.snapshot_id,
    ):
        raise ValueError("control assessment is not for the requested target")
    validate_assessment(assessment, controls_fixture_index=controls)


def _gate(summary: RiskSummary, dates: tuple[date, ...], risk: FixtureIndex, controls: ControlsIntegrityFixtureIndex) -> _GatedTarget:
    """Apply the v1 control gate, then retrieve and check the facts, on a hold as well."""
    node, measure, day, pin = summary.node_ref, summary.measure_type, summary.as_of_date, summary.snapshot_id
    result = assess_integrity(node, measure, day, pin, risk_fixture_index=risk, controls_fixture_index=controls)
    if isinstance(result, ServiceError):
        control = TargetInvestigationResult(node_ref=node, measure_type=measure, outcome_kind=OutcomeKind.SERVICE_ERROR, service_error=result)
    else:
        _check_assessment(result, summary, controls)
        control = TargetInvestigationResult(node_ref=node, measure_type=measure, outcome_kind=OutcomeKind.ASSESSMENT, assessment=result)
    handoff = _build_handoff_entry(control)

    history = get_risk_history(node, measure, dates[0], dates[-1], snapshot_id=pin, fixture_index=risk)
    validate_profile_history(summary, history, fixture_index=risk)
    eligible = allow_analysis(handoff.handoff_status, comparison_quality(summary, history, dates))
    return _GatedTarget(summary=summary, control=control, handoff=handoff, history=history, eligible=eligible)


def _final_profile(
    summary: RiskSummary, history: RiskHistorySeries, quant: QuantInterpretation | None, series: TimeSeriesAssessment | None, risk: FixtureIndex
) -> RiskChangeProfile:
    """Take the profile from the walker results, or directly when there is none, and check it against the pinned evidence."""
    if quant is not None and series is not None and quant.risk_change_profile != series.risk_change_profile:
        raise ValueError("the walkers returned different profiles")
    profile: RiskChangeProfile | ServiceError
    if quant is not None:
        profile = quant.risk_change_profile
    elif series is not None:
        profile = series.risk_change_profile
    else:
        profile = get_risk_change_profile(
            summary.node_ref, summary.measure_type, summary.as_of_date, snapshot_id=summary.snapshot_id, fixture_index=risk
        )
    if isinstance(profile, ServiceError):
        raise ValueError(f"a selected target has no profile ({profile.status_code})")
    if any(getattr(profile, name) != getattr(summary, name) for name in RiskSummary.model_fields):
        raise ValueError("profile disagrees with the selected risk summary")
    # The summary carries no volatility classification, so only this check covers them.
    validate_profile_history(profile, history, fixture_index=risk)
    return profile


def _investigate(target: _GatedTarget, dates: tuple[date, ...], risk: FixtureIndex) -> TargetResultV2:
    """Interpret an eligible target, check its final profile and record its result."""
    summary, control, handoff = target.summary, target.control, target.handoff
    quant: QuantInterpretation | None = None
    series: TimeSeriesAssessment | None = None
    quant_error: ServiceError | None = None
    series_error: ServiceError | None = None
    if target.eligible:
        node, measure, day, pin = summary.node_ref, summary.measure_type, summary.as_of_date, summary.snapshot_id
        quant_result = summarize_change(node, measure, day, snapshot_id=pin, fixture_index=risk)
        series_result = assess_time_series(node, measure, day, snapshot_id=pin, fixture_index=risk)
        if isinstance(quant_result, ServiceError):
            quant_error = quant_result
        else:
            quant_result.validate_for_handoff()
            quant = quant_result
        if isinstance(series_result, ServiceError):
            series_error = series_result
        else:
            series_result.validate_for_handoff()
            series = series_result

    profile = _final_profile(summary, target.history, quant, series, risk)
    quality = comparison_quality(profile, target.history, dates)
    failed = any(error is not None for error in (control.service_error, quant_error, series_error))
    outcome = TargetOutcome.FAILED if failed else TargetOutcome.ASSESSED
    return TargetResultV2(
        node_ref=summary.node_ref,
        outcome=outcome,
        quality=quality,
        assessment=control.assessment,
        control_handoff=handoff,
        service_error=control.service_error,
        profile=profile,
        history=target.history,
        quant_interpretation=quant,
        quant_service_error=quant_error,
        time_series_assessment=series,
        time_series_service_error=series_error,
        handoff_status=final_handoff(handoff.handoff_status, quality, failed, quant, series),
        driver_status=driver_status(quant, series),
        next_action=follow_up(outcome, handoff.handoff_status, quality, quant),
    )


def _unselected(node: NodeRef, outcome: TargetOutcome, error: ServiceError) -> TargetResultV2:
    return TargetResultV2(
        node_ref=node,
        outcome=outcome,
        quality=RiskQuality.UNAVAILABLE,
        service_error=error,
        driver_status=driver_status(None, None),
        next_action=follow_up(outcome, None, RiskQuality.UNAVAILABLE, None),
    )


def start_daily_run_v2(
    as_of_date: date,
    snapshot_id: str,
    candidate_targets: tuple[NodeRef, ...],
    measure_type: MeasureType,
    *,
    risk_fixture_index: FixtureIndex | None = None,
    controls_fixture_index: ControlsIntegrityFixtureIndex | None = None,
    unit: RiskUnit = RiskUnit.FIXTURE_UNITS,
    supersedes_run_id: str | None = None,
) -> DailyRunResultV2:
    """Investigate each requested target against one pinned snapshot, in request order.

    The control gate runs before any interpretation and nothing later releases a hold.
    An omitted index means that module's default pack, read once. Every call uses the
    same packs, which the manifest pins. The run records ``unit`` and
    ``supersedes_run_id`` as the caller's own claims.

    Missing inputs and service errors become explicit target outcomes. An invalid
    request, a malformed pack or contradictory evidence raises ValueError, with no
    result and no ``daily_run_v2`` event.
    """
    start = timer_start()
    _check_request(as_of_date, snapshot_id, candidate_targets, measure_type, unit, supersedes_run_id)
    risk, controls = _pinned_indexes(risk_fixture_index, controls_fixture_index)
    for snapshot in (risk.get_snapshot(snapshot_id), controls.get_snapshot(snapshot_id)):
        if snapshot is not None and snapshot.as_of_date != as_of_date:
            raise ValueError("snapshot_id is held for another date than as_of_date")
    manifest = pin_inputs(risk.pack, controls.pack)

    def select(node: NodeRef) -> RiskSummary | ServiceError:
        return get_risk_summary(node, measure_type, as_of_date, snapshot_id=snapshot_id, fixture_index=risk)

    first = select(candidate_targets[0])
    readiness = ReadinessState.READY
    reasons: tuple[str, ...] = ()
    dates: tuple[date, ...] = ()
    if isinstance(first, ServiceError) and first.status_code in _READINESS_BLOCKING_STATUS_CODES:
        readiness, reasons = ReadinessState.BLOCKED, (first.status_code,)
        targets = tuple(_unselected(node, TargetOutcome.SKIPPED, first) for node in candidate_targets)
    else:
        if isinstance(first, ServiceError):
            reasons = (_READINESS_CANARY_MISSING_NODE_REASON,)
        selections = (first, *(select(node) for node in candidate_targets[1:]))
        for node, selection in zip(candidate_targets, selections, strict=True):
            if isinstance(selection, ServiceError):
                if selection.status_code != "MISSING_NODE":
                    raise ValueError(f"unexpected selection error ({selection.status_code})")
            elif (selection.node_ref, selection.measure_type, selection.as_of_date, selection.snapshot_id) != (
                node,
                measure_type,
                as_of_date,
                snapshot_id,
            ):
                raise ValueError("risk summary is not for the requested target")
        dates = get_profile_dates(as_of_date, fixture_index=risk)
        # Gate every target first, so a contradiction in any of them stops the run before interpretation.
        gated = [selection if isinstance(selection, ServiceError) else _gate(selection, dates, risk, controls) for selection in selections]
        targets = tuple(
            _unselected(node, TargetOutcome.EXCLUDED, item) if isinstance(item, ServiceError) else _investigate(item, dates, risk)
            for node, item in zip(candidate_targets, gated, strict=True)
        )

    outcomes = tuple(target.outcome for target in targets)
    result = DailyRunResultV2(
        run_id=derive_run_id(as_of_date, snapshot_id, candidate_targets, measure_type, unit, supersedes_run_id, manifest),
        as_of_date=as_of_date,
        snapshot_id=snapshot_id,
        measure_type=measure_type,
        candidate_targets=candidate_targets,
        unit=unit,
        supersedes_run_id=supersedes_run_id,
        manifest=manifest,
        profile_dates=dates,
        readiness_state=readiness,
        readiness_reason_codes=reasons,
        targets=targets,
        assessed_count=outcomes.count(TargetOutcome.ASSESSED),
        terminal_status=terminal_status(readiness, targets),
        partial=is_partial(outcomes),
        degraded=is_degraded(targets),
        orchestrator_version=manifest.orchestrator_version,
        generated_at=generated_at(targets, as_of_date),
    )
    emit_operation(
        "daily_run_v2",
        status=canonical_terminal_run_status_status(result.terminal_status),
        start_time=start,
        include_trace_context=False,
        run_id=result.run_id,
        snapshot_id=snapshot_id,
        orchestrator_version=manifest.orchestrator_version,
        quant_version=manifest.quant_version,
        time_series_version=manifest.time_series_version,
        requested_count=len(candidate_targets),
        assessed_count=result.assessed_count,
    )
    return result
