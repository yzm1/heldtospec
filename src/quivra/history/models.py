from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HistoricalRun(BaseModel):
    """Represents a single execution run."""

    run_id: str
    timestamp: datetime
    config_hash: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: str  # success, failure, partial
    duration_ms: int | None = None

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp_to_utc(cls, value: datetime) -> datetime:
        """Keep persisted ISO timestamps lexically sortable by instant.

        Naive timestamps were historically accepted, so interpret them as UTC
        instead of rejecting existing callers. Aware values are converted.
        """
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class HistoricalMetricResult(BaseModel):
    """Represents a single metric result from a run."""

    run_id: str
    #: Holds the **analysis task** name, not the data source name -
    #: `cli/runner.py` writes `record["task_name"]` here. The column and field
    #: are misnamed rather than mis-populated, and renaming either would orphan
    #: every baseline already stored against the current key
    #: (`source_name, metric_name, column_name`), so the name stays and this
    #: note explains it. Two tasks reading one data source therefore keep
    #: separate baselines, which is usually what you want anyway.
    source_name: str
    metric_name: str
    column_name: str | None = None
    metric_value: float | None = None  # For numeric analysis
    metric_value_str: str | None = None  # For display/complex types
    attributes: dict[str, Any] = Field(default_factory=dict)
    passed: bool = True

    model_config = ConfigDict(arbitrary_types_allowed=True)
