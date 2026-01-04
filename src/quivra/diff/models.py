from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ColumnChange:
    column: str
    old_type: str
    new_type: str


@dataclass
class SchemaDiff:
    added_columns: list[str] = field(default_factory=list)
    removed_columns: list[str] = field(default_factory=list)
    type_changes: list[ColumnChange] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.added_columns or self.removed_columns or self.type_changes)


@dataclass
class NumericStatDiff:
    metric: str
    old_value: float
    new_value: float
    pct_change: float


@dataclass
class ColumnStatsDiff:
    column: str
    stats: list[NumericStatDiff] = field(default_factory=list)
    new_values: list[Any] = field(default_factory=list)
    missing_values: list[Any] = field(default_factory=list)


@dataclass
class StatsDiff:
    old_row_count: int
    new_row_count: int
    row_count_diff: int
    row_count_pct: float
    column_diffs: dict[str, ColumnStatsDiff] = field(default_factory=dict)


@dataclass
class DiffResult:
    dataset_name: str
    schema_diff: SchemaDiff
    stats_diff: StatsDiff | None = None
