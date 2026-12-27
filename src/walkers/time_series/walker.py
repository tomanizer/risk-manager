"""Time Series Walker v1 entry point (PRD-4.3).

Signature only: classification and the upstream call follow in WI-4.3.3.
Defaults mirror ``get_risk_change_profile`` and must change in lockstep with it.
"""

from __future__ import annotations

from datetime import date

from src.modules.risk_analytics.contracts import MeasureType, NodeRef
from src.modules.risk_analytics.fixtures import FixtureIndex
from src.shared import ServiceError

from .contracts import TimeSeriesAssessment

WALKER_VERSION = "time_series-v1.0.0"


def assess_time_series(
    node_ref: NodeRef,
    measure_type: MeasureType,
    as_of_date: date,
    compare_to_date: date | None = None,
    lookback_window: int = 60,
    require_complete: bool = False,
    snapshot_id: str | None = None,
    fixture_index: FixtureIndex | None = None,
) -> TimeSeriesAssessment | ServiceError:
    """Interpret one risk series against its history; not implemented until WI-4.3.3."""
    raise NotImplementedError("Classification follows in WI-4.3.3")
