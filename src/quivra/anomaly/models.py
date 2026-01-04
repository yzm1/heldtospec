from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field


class AnomalyConfig(BaseModel):
    """Configuration for anomaly detection."""

    enabled: bool = True
    sensitivity: Literal["low", "medium", "high"] = "medium"
    algorithm: Literal["zscore", "iqr", "mad"] = "zscore"
    min_samples: int = 10


class MetricIdentity(BaseModel):
    """Unique identifier for a metric."""

    dataset: str
    check_name: str
    metric_name: str
    column: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)

    def to_key(self) -> str:
        """Generate a unique string key for this metric."""
        parts = [self.dataset, self.check_name, self.metric_name]
        if self.column:
            parts.append(self.column)
        # Sort tags for consistent key
        if self.tags:
            tag_str = "_".join(f"{k}={v}" for k, v in sorted(self.tags.items()))
            parts.append(tag_str)
        return "::".join(parts)


class BaselineStats(BaseModel):
    """Statistical properties of the baseline."""

    sample_count: int
    mean: float | None = None
    stddev: float | None = None
    min: float | None = None
    max: float | None = None
    median: float | None = None
    q1: float | None = None
    q3: float | None = None
    mad: float | None = None  # Median Absolute Deviation
    last_updated: datetime = Field(default_factory=datetime.now)


class Baseline(BaseModel):
    """Stored baseline for a metric."""

    identity: MetricIdentity
    stats: BaselineStats
    # We store recent history to allow recomputing stats (e.g. rolling window)
    # In a real production system, this might be stored separately or summarized.
    recent_values: list[float] = Field(default_factory=list)


class AnomalyResult(BaseModel):
    """Result of an anomaly check."""

    identity: MetricIdentity
    is_anomaly: bool
    severity: Literal["info", "low", "medium", "high"]
    score: float  # z-score, or deviation factor
    current_value: float
    expected_range: tuple[float, float] | None = None  # (min, max)
    algorithm: str
    message: str
    timestamp: datetime = Field(default_factory=datetime.now)
