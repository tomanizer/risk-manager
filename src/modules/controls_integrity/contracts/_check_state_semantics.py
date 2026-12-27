"""Shared PASS / WARN / FAIL / UNKNOWN invariants for reason_codes and evidence_refs.

Canonical rules match PRD-2.1 as encoded on ControlCheckResult (WI-2.1.5).

``evidence_refs`` is typed loosely to avoid a circular import with ``models.py``;
callers pass the same tuples used on ``ControlCheckResult`` / ``NormalizedControlRecord``.
"""

from __future__ import annotations

from typing import Any

from .enums import CheckState, CheckType, ReasonCode


def _validate_check_state_reason_evidence(
    check_type: CheckType,
    check_state: CheckState,
    reason_codes: tuple[ReasonCode, ...],
    evidence_refs: tuple[Any, ...],
) -> None:
    """Enforce check_state ↔ reason_codes ↔ evidence_refs invariants.

    Matches ``ControlCheckResult.validate_result`` semantics: ``PASS`` has empty
    ``reason_codes`` and ``evidence_refs``. Every other state needs a reason.
    ``WARN``/``FAIL`` require at least one
    evidence ref unless ``EVIDENCE_REF_MISSING`` is present; ``UNKNOWN`` may use
    empty evidence only when ``CHECK_RESULT_MISSING`` or ``EVIDENCE_REF_MISSING``
    is present in ``reason_codes``.
    """
    state = check_state

    if state == CheckState.PASS:
        if reason_codes:
            raise ValueError("reason_codes must be empty when check_state is PASS")
        if evidence_refs:
            raise ValueError("evidence_refs must be empty when check_state is PASS")
        return

    if not reason_codes:
        raise ValueError(f"reason_codes must contain at least one reason when check_state is {state}")

    for code in reason_codes:
        if code in (ReasonCode.EVIDENCE_REF_MISSING, ReasonCode.CONTROL_ROW_DEGRADED):
            continue
        if state == CheckState.UNKNOWN and code == ReasonCode.CHECK_RESULT_MISSING:
            continue
        if code.value != f"{check_type.value}_{state.value}":
            raise ValueError(f"reason_codes contains {code} inconsistent with {check_type} {state}")

    if state in (CheckState.WARN, CheckState.FAIL):
        if not evidence_refs and ReasonCode.EVIDENCE_REF_MISSING not in reason_codes:
            raise ValueError(f"evidence_refs must contain at least one reference when check_state is {state}")
        return

    if state == CheckState.UNKNOWN:
        if not evidence_refs:
            if ReasonCode.CHECK_RESULT_MISSING not in reason_codes and ReasonCode.EVIDENCE_REF_MISSING not in reason_codes:
                raise ValueError(
                    "evidence_refs may be empty for UNKNOWN check_state only when reason_codes includes CHECK_RESULT_MISSING or EVIDENCE_REF_MISSING"
                )
        return

    raise ValueError(f"Unsupported check_state for validation: {state!r}")
