from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HistoricalRun(BaseModel):
    """Represents a single execution run."""

    run_id: str
    timestamp: datetime
    config_hash: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: str  # success, failure, partial
    duration_ms: int | None = None


class HistoricalMetricResult(BaseModel):
    """Represents a single metric result from a run."""

    run_id: str
    source_name: str
    metric_name: str
    column_name: str | None = None
    metric_value: float | None = None  # For numeric analysis
    metric_value_str: str | None = None  # For display/complex types
    attributes: dict[str, Any] = Field(default_factory=dict)
    passed: bool = True

    model_config = ConfigDict(arbitrary_types_allowed=True)
