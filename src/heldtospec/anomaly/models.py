import json
import math
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class AnomalyConfig(BaseModel):
    """Configuration for anomaly detection.

    The runtime twin of `heldtospec.config.anomaly.AnomalyDetectionConfig`; the two
    carry the same fields and `watch.run_detection` maps one to the other.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    sensitivity: Literal["low", "medium", "high"] = "medium"
    algorithm: Literal["zscore", "iqr", "mad"] = "zscore"
    #: Minimum baseline observations required before a value is judged.
    min_samples: int = Field(default=10, ge=1)


class MetricIdentity(BaseModel):
    """Unique identifier for a metric."""

    dataset: str
    check_name: str
    metric_name: str
    column: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)

    def to_key(self) -> str:
        """Generate a deterministic, injective string key for this metric."""
        return json.dumps(
            {
                "dataset": self.dataset,
                "check_name": self.check_name,
                "metric_name": self.metric_name,
                "column": self.column,
                "tags": self.tags,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def _legacy_key(self) -> str:
        """Return the delimiter key used by baseline files before 0.3.0."""
        parts = [self.dataset, self.check_name, self.metric_name]
        if self.column:
            parts.append(self.column)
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
    last_updated: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Baseline(BaseModel):
    """Stored baseline for a metric."""

    identity: MetricIdentity
    stats: BaselineStats
    # We store recent history to allow recomputing stats (e.g. rolling window)
    # In a real production system, this might be stored separately or summarized.
    recent_values: list[float] = Field(default_factory=list)


#: Finite stand-in for an infinite anomaly score during serialisation.
#: Detectors return float("inf") for "deviation from a constant baseline", but
#: JSON has no Infinity literal and pydantic writes it as `null` - which is
#: indistinguishable from "not computed", and loses the ordering exactly when
#: the signal is strongest. Serialising to a very large finite number keeps
#: sorting by score meaningful for downstream consumers.
INFINITE_SCORE_SENTINEL = 1e308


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
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_serializer("score")
    def _serialize_score(self, value: float) -> float:
        """Keep an infinite score representable (and sortable) in JSON."""
        if math.isinf(value):
            return INFINITE_SCORE_SENTINEL if value > 0 else -INFINITE_SCORE_SENTINEL
        return value
