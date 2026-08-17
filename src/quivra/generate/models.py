from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class DataType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    JSON = "json"


class DistributionType(str, Enum):
    UNIFORM = "uniform"
    NORMAL = "normal"
    EXPONENTIAL = "exponential"
    FIXED = "fixed"  # Always same value
    SEQUENCE = "sequence"  # 1, 2, 3...
    CATEGORICAL = "categorical"  # From allowed values


class ColumnSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    data_type: DataType
    nullable: bool = False
    #: Bounded because it is a probability. Unbounded, `null_probability: 5`
    #: - the natural way to write "5%" - was accepted silently.
    null_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    unique: bool = False

    # Constraints
    min_value: int | float | str | None = None
    max_value: int | float | str | None = None
    allowed_values: list[Any] | None = None
    regex_pattern: str | None = None

    # Distribution settings
    distribution: DistributionType = DistributionType.UNIFORM
    distribution_params: dict[str, Any] = Field(default_factory=dict)

    # Relationships
    references: str | None = None  # "dataset.column"


class TableSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    row_count: int = Field(ge=0)
    columns: list[ColumnSpec]
    seed: int | None = None


class GenerationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tables: list[TableSpec]
    #: Set by `planner.plan()` alongside each `TableSpec.seed`, and read by
    #: nothing - the table-level seed is what generation uses. Kept because it
    #: records the plan's provenance, but it is not a live knob.
    seed: int | None = None
