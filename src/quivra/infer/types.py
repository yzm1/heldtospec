from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class ColumnProfile:
    """Profile for a single column."""

    name: str
    inferred_type: str  # string, integer, float, date, boolean, json, etc.
    nullable: bool
    null_percentage: float
    unique_percentage: float
    source_dtype: str | None = None
    min_value: Any | None = None
    max_value: Any | None = None
    mean: float | None = None
    stddev: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern_regex: str | None = None  # Auto-detected patterns (e.g., emails, UUIDs)
    allowed_values: list[Any] | None = None  # For low-cardinality columns
    sample_values: list[Any] = field(default_factory=list)  # Representative examples


@dataclass
class InferredSchema:
    """Inferred schema from sample data."""

    columns: list[ColumnProfile]
    row_sample_size: int
    inference_timestamp: str
    confidence: float  # 0.0-1.0 based on sample size
