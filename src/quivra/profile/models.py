from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class NumericStats:
    min: float
    max: float
    mean: float
    std: float
    q25: float
    median: float
    q75: float
    zeros: int
    negatives: int
    histogram: dict[str, int] | None = None


@dataclass
class StringStats:
    min_length: int
    max_length: int
    avg_length: float
    distinct_count: int
    top_values: dict[str, int] = field(default_factory=dict)
    patterns: dict[str, int] = field(
        default_factory=dict
    )  # e.g. {"email": 50, "url": 10}


@dataclass
class TemporalStats:
    min: str
    max: str
    range_days: float


@dataclass
class BooleanStats:
    true_count: int
    false_count: int


@dataclass
class ColumnProfile:
    name: str
    dtype: str
    total_count: int
    null_count: int
    null_pct: float
    distinct_count: int | None = None
    numeric_stats: NumericStats | None = None
    string_stats: StringStats | None = None
    temporal_stats: TemporalStats | None = None
    boolean_stats: BooleanStats | None = None
    samples: list[Any] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class TableProfile:
    name: str
    row_count: int
    column_count: int
    size_bytes: int
    columns: dict[str, ColumnProfile] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
