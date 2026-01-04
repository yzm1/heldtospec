from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field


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
    name: str
    data_type: DataType
    nullable: bool = False
    null_probability: float = 0.0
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
    name: str
    row_count: int
    columns: list[ColumnSpec]
    seed: int | None = None


class GenerationPlan(BaseModel):
    tables: list[TableSpec]
    seed: int | None = None
