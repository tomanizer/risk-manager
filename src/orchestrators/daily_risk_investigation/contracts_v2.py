"""Typed results of the v2 daily run (PRD-5.1-v2 "Result contract")."""

from __future__ import annotations

import typing
from collections.abc import Mapping
from datetime import date, datetime
from itertools import pairwise
from types import NoneType, UnionType

from pydantic import BaseModel, Field, ModelWrapValidatorHandler, ValidationInfo, model_validator

from src.modules.controls_integrity import IntegrityAssessment, validate_assessment
from src.modules.risk_analytics import PROFILE_WINDOW_DAYS, RiskChangeProfile, validate_saved_profile_history, validate_saved_profile_sources
from src.modules.risk_analytics.contracts import MeasureType, NodeRef, RiskHistorySeries
from src.modules.risk_analytics.fixtures import FixtureIndex
from src.shared import ServiceError
from src.walkers.quant import QuantInterpretation
from src.walkers.time_series import TimeSeriesAssessment

from .orchestrator import (
    _READINESS_BLOCKING_STATUS_CODES,
    _READINESS_CANARY_MISSING_NODE_REASON,
    _build_handoff_entry,
    HandoffStatus,
    OutcomeKind,
    ReadinessState,
    TargetHandoffEntry,
    TargetInvestigationResult,
    TerminalRunStatus,
)
from .policy_v2 import (
    DriverStatus,
    NextAction,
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
from .replay_v2 import ORCHESTRATOR_VERSION, FrozenModel, ReplayManifest, RiskUnit, derive_run_id

# The pattern engine matches `$` only at the very end, so a trailing newline is rejected.
_RUN_ID_PATTERN = r"^drun_[0-9a-f]{64}$"


def _check_typed_copy(value: BaseModel) -> None:
    """Check declared fields without replacing the supplied instance.

    A model_copy(update=...) skips validation, as can an already typed nested
    model. Dump in Python mode so strict validation still sees the enum types
    and tuple containers. Serializer errors also catch invalid iterators before
    a nested model can consume them.
    """
    try:
        fields = value.model_dump(warnings="error")
    except (TypeError, ValueError) as error:
        reason = {
            IntegrityAssessment: "control assessment contradicts its declared types",
            TargetHandoffEntry: "control handoff contradicts its declared types",
            QuantInterpretation: "Quant interpretation does not follow its declared types",
            TimeSeriesAssessment: "Time Series assessment does not follow its declared types",
        }.get(type(value), f"invalid {type(value).__name__} fields")
        raise ValueError(f"{reason}: {error}") from error
    if type(value).model_validate(fields, strict=True) != value:
        raise ValueError(f"{type(value).__name__} changes under validation")


def _prepare_nested_model(kind: object, value: object) -> object:
    # Nested daily results make the same checks at their own boundary.
    if not isinstance(kind, type) or not issubclass(kind, BaseModel) or issubclass(kind, _CheckedResult):
        return value
    if isinstance(value, kind):
        _check_typed_copy(value)
    elif isinstance(value, Mapping):
        return _prepare_inputs(kind, value)
    return value


def _prepare_inputs(model: type[BaseModel], values: Mapping[str, object]) -> dict[str, object]:
    """Follow only the finite declared model structure, even if the input contains a cycle.

    Some upstream before-validators check for dict explicitly. Give them
    ordinary dictionaries and retain the original typed instances. Reject
    unsupported sequences before any validator can reorder or consume them.
    """
    fields = dict(values)
    for name, field in model.model_fields.items():
        value = fields.get(name)
        if value is None:
            continue
        kind = field.annotation
        # These contracts contain optional models and homogeneous tuples.
        if isinstance(kind, UnionType):
            kind = next(option for option in typing.get_args(kind) if option is not NoneType)
        if typing.get_origin(kind) is tuple:
            if not isinstance(value, (list, tuple)):
                raise ValueError(f"{name} must be a tuple or list")
            item_type = typing.get_args(kind)[0]
            items = (_prepare_nested_model(item_type, item) for item in value)
            fields[name] = tuple(items) if isinstance(value, tuple) else list(items)
        else:
            fields[name] = _prepare_nested_model(kind, value)
    return fields


class _CheckedResult(FrozenModel):
    """Apply the same validation to Python mappings and already typed daily results."""

    @model_validator(mode="wrap")
    @classmethod
    def check_inputs(cls, data: object, handler: ModelWrapValidatorHandler[typing.Self], info: ValidationInfo) -> typing.Self:
        if isinstance(data, cls):
            # Existing instances otherwise skip field validation. Recheck the
            # original typed children and keep the valid instance unchanged.
            fields = {name: value for name, value in vars(data).items() if name in cls.model_fields}
            if cls.model_validate(fields, strict=True) != data:
                raise ValueError(f"{cls.__name__} changes under validation")
            return data
        if info.mode == "python" and isinstance(data, Mapping):
            data = _prepare_inputs(cls, data)
        return handler(data)


def _check_recorded_fields(profile: Mapping[str, object]) -> None:
    """Require explicit evidence before numeric coercion, including on unchecked typed copies."""
    if type(profile.get("history_points_used")) is not int:
        raise ValueError("history_points_used must be a recorded integer")
    prior = profile.get("previous_value")
    for field, nullable in (("delta_abs", prior is None), ("delta_pct", prior is None or prior == 0)):
        if field not in profile or (profile[field] is None) != nullable:
            raise ValueError(f"{field} must be recorded and consistent with the prior value")
        if profile[field] is not None and type(profile[field]) not in (int, float):
            raise ValueError(f"{field} must be a recorded number")


class TargetResultV2(_CheckedResult):
    """Evidence, control decision and follow-up action for one requested target.

    A target cannot be built if its outcome, routing or walker results contradict the
    evidence it carries. DailyRunResultV2 checks the request, the pinned versions
    and the recorded quality against the evidence for the whole run.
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

    @model_validator(mode="before")
    @classmethod
    def require_recorded_fields(cls, data: object) -> object:
        """Check raw fields before the risk model can calculate missing deltas or coerce numbers."""
        if not isinstance(data, Mapping):
            return data
        profiles = [data.get("profile")]
        for name in ("quant_interpretation", "time_series_assessment"):
            walker = data.get(name)
            if isinstance(walker, Mapping):
                profiles.append(walker.get("risk_change_profile"))
        for profile in profiles:
            if not isinstance(profile, Mapping):
                continue
            _check_recorded_fields(profile)
        return data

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
        # Existing model instances bypass raw input validation. In an unchecked
        # copy a Boolean can compare equal to a genuine delta of zero or one.
        _check_recorded_fields(vars(self.profile))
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
                _check_recorded_fields(vars(interpretation.risk_change_profile))
                if interpretation.risk_change_profile != self.profile:
                    raise ValueError("walker evidence must match the target profile")
                interpretation.validate_for_handoff()

        failed = any(error is not None for error in (self.service_error, self.quant_service_error, self.time_series_service_error))
        if failed != (self.outcome == TargetOutcome.FAILED):
            raise ValueError("target outcome must reflect service failures")
        return control


def _scope_evidence(value: object) -> object:
    """Ignore display names only on NodeRefs when comparing evidence for a repeated scope."""
    if isinstance(value, NodeRef):
        return FixtureIndex.node_key(value)
    if isinstance(value, BaseModel):
        return {field: _scope_evidence(getattr(value, field)) for field in type(value).model_fields}
    if isinstance(value, tuple):
        return tuple(_scope_evidence(item) for item in value)
    return value


class DailyRunResultV2(_CheckedResult):
    """One v2 daily run: the request, its pins and one result for each requested target.

    Construction and JSON reload check internal consistency without retrieval.
    Verifying the source content requires replay with the original packs.
    """

    run_id: str = Field(pattern=_RUN_ID_PATTERN, strict=True)
    as_of_date: date
    snapshot_id: str = Field(strict=True)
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

    @model_validator(mode="after")
    def validate_run(self) -> DailyRunResultV2:
        """Reject contradictions between the request, manifest, evidence and run decisions."""
        if not self.snapshot_id.strip():
            raise ValueError("snapshot_id must be a nonblank string")
        if self.orchestrator_version != ORCHESTRATOR_VERSION or self.manifest.orchestrator_version != ORCHESTRATOR_VERSION:
            raise ValueError("result and manifest require the current orchestrator version")
        if self.run_id != derive_run_id(
            self.as_of_date, self.snapshot_id, self.candidate_targets, self.measure_type, self.unit, self.supersedes_run_id, self.manifest
        ):
            raise ValueError("run ID disagrees with the request or manifest")
        if tuple(target.node_ref for target in self.targets) != self.candidate_targets:
            raise ValueError("every requested target must be represented in order")
        self._check_readiness()

        scopes: dict[tuple[str, str | None, str, str], TargetResultV2] = {}
        pairs: list[tuple[RiskChangeProfile, RiskHistorySeries]] = []
        for target in self.targets:
            first = scopes.setdefault(FixtureIndex.node_key(target.node_ref), target)
            if first != target and _scope_evidence(first) != _scope_evidence(target):
                raise ValueError("repeated scope must have the same evidence and outcome")
            self._check_pins(target)
            if target.profile is not None and target.history is not None:
                validate_saved_profile_history(target.profile, target.history, profile_dates=self.profile_dates)
                if target.quality != comparison_quality(target.profile, target.history, self.profile_dates):
                    raise ValueError("risk quality disagrees with the profile and history")
                pairs.append((target.profile, target.history))
        validate_saved_profile_sources(tuple(pairs))
        self._check_completion()
        return self

    def _check_readiness(self) -> None:
        first = self.targets[0]
        dates = self.profile_dates
        if (self.readiness_state == ReadinessState.BLOCKED) != (first.outcome == TargetOutcome.SKIPPED):
            raise ValueError("readiness state disagrees with the first target")
        if self.readiness_state == ReadinessState.BLOCKED:
            if dates:
                raise ValueError("a blocked run must have no profile dates")
            if first.service_error is None or self.readiness_reason_codes != (first.service_error.status_code,):
                raise ValueError("readiness reason codes must record the blocking error")
            if any(t.outcome != TargetOutcome.SKIPPED or t.service_error != first.service_error for t in self.targets):
                raise ValueError("a blocked run must skip all targets with the same error")
            return

        if not dates or dates[-1] != self.as_of_date or any(a >= b for a, b in pairwise(dates)):
            raise ValueError("profile dates must be strictly increasing and end on as_of_date")
        if any(t.outcome == TargetOutcome.SKIPPED for t in self.targets):
            raise ValueError("a ready run cannot skip targets")
        reasons = (_READINESS_CANARY_MISSING_NODE_REASON,) if first.outcome == TargetOutcome.EXCLUDED else ()
        if self.readiness_reason_codes != reasons:
            raise ValueError("readiness reason codes disagree with the first target")

    def _check_pins(self, target: TargetResultV2) -> None:
        # The target checks its handoff and the nested walker profiles. The risk
        # validator checks history against the profile, including its service version.
        for result, pin in ((target.profile, self.manifest.risk), (target.assessment, self.manifest.controls)):
            if result is None:
                continue
            if (result.node_ref, result.measure_type, result.as_of_date, result.snapshot_id) != (
                target.node_ref,
                self.measure_type,
                self.as_of_date,
                self.snapshot_id,
            ):
                raise ValueError("target evidence disagrees with the requested scope, measure, date or snapshot")
            if (result.data_version, result.service_version) != (pin.data_version, pin.service_version):
                raise ValueError("pack versions disagree with the manifest")
        # A version without a returned result is a historical record.
        if target.quant_interpretation is not None and target.quant_interpretation.walker_version != self.manifest.quant_version:
            raise ValueError("Quant version must match the manifest")
        if target.time_series_assessment is not None and target.time_series_assessment.walker_version != self.manifest.time_series_version:
            raise ValueError("Time Series version must match the manifest")

    def _check_completion(self) -> None:
        outcomes = tuple(target.outcome for target in self.targets)
        if self.assessed_count != outcomes.count(TargetOutcome.ASSESSED):
            raise ValueError("assessed_count must match target outcomes")
        if self.partial != is_partial(outcomes):
            raise ValueError("partial must reflect coverage")
        if self.degraded != is_degraded(self.targets):
            raise ValueError("degraded must reflect risk and control quality")
        if self.terminal_status != terminal_status(self.readiness_state, self.targets):
            raise ValueError("terminal_status must reflect readiness and target results")
        if self.generated_at != generated_at(self.targets, self.as_of_date):
            raise ValueError("generated_at disagrees with the assessment evidence")
