# src/quivra/config/v2/models.py

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ParameterizedMetric(BaseModel):
    """Represents a metric with parameters."""
    name: str
    params: Dict[str, Any] = Field(default_factory=dict)
    
    model_config = ConfigDict(extra="forbid")

MetricSpec = Union[str, ParameterizedMetric]

class Condition(BaseModel):
    """Expectations for metric values."""
    min: Optional[float] = None
    max: Optional[float] = None
    eq: Optional[Any] = None
    # Future: regex, set membership, etc.
    
    model_config = ConfigDict(extra="forbid")

class ColumnSelection(BaseModel):
    include: Optional[List[str]] = None
    exclude: Optional[List[str]] = None

class JoinDefinition(BaseModel):
    left: str
    right: str
    on: Union[str, List[str]]
    how: Literal["inner", "left", "right", "outer", "cross", "semi", "anti"] = "inner"

class DatasetDefinition(BaseModel):
    """Defines a data source."""
    source: Union[str, List[str], None] = None
    join: Optional[JoinDefinition] = None
    contract: Optional[str] = None
    columns: Optional[ColumnSelection] = None
    filter: Optional[str] = None
    
    @model_validator(mode="after")
    def validate_source_or_join(self) -> "DatasetDefinition":
        if self.source is None and self.join is None:
            raise ValueError("Dataset must have either 'source' or 'join' defined.")
        if self.source is not None and self.join is not None:
            raise ValueError("Dataset cannot have both 'source' and 'join' defined.")
        return self

class ReferenceDefinition(BaseModel):
    column: str
    parent: str # format: dataset.column

class AnomalyDefinition(BaseModel):
    enabled: bool = True
    sensitivity: Literal["low", "medium", "high"] = "medium"

class ColumnCheck(BaseModel):
    """Checks applied to a specific column."""
    metrics: List[MetricSpec]
    expect: Optional[Dict[str, Condition]] = None

class CheckDefinition(BaseModel):
    """Defines a validation rule."""
    dataset: str
    scope: Literal[
        "table",
        "each_column",
        "each_row",
        "partitioned",
        "sampled",
        "windowed",
        "correlation"
    ] = "table"
    
    # Single metric shorthand
    metric: Optional[MetricSpec] = None
    
    # Multiple metrics
    metrics: Optional[List[MetricSpec]] = None
    
    # Expectations
    # If single metric, can be Condition. If multiple, must be Dict[str, Condition]
    expect: Union[Condition, Dict[str, Condition], None] = None
    
    options: Dict[str, Any] = Field(default_factory=dict)
    
    # Per-column overrides/definitions
    by_column: Optional[Dict[str, ColumnCheck]] = None
    
    # Expression check shorthand
    expr: Optional[str] = None
    
    # Cross-table reference
    references: Optional[ReferenceDefinition] = None
    
    # Anomaly detection
    anomaly: Optional[AnomalyDefinition] = None

    @model_validator(mode="after")
    def validate_check_logic(self) -> "CheckDefinition":
        # If expr is present, it implies a metric (expr_check)
        if self.expr:
            if self.metric or self.metrics:
                # It's allowed to mix, but usually expr stands alone or with specific metrics
                pass
        
        # Validate expect type matches metric/metrics
        if self.metric and isinstance(self.expect, dict) and not isinstance(self.expect, Condition):
             # If expect is a dict, keys must match metric name? 
             # Or maybe we allow dict even for single metric?
             pass
             
        return self

class OutputDefinition(BaseModel):
    type: Literal["json", "csv", "markdown", "parquet", "console"]
    path: Optional[str] = None
    options: Dict[str, Any] = Field(default_factory=dict)

class SettingsDefinition(BaseModel):
    fail_fast: bool = False
    parallel: bool = True
    verbosity: Literal["quiet", "normal", "verbose"] = "normal"

class RootConfigV2(BaseModel):
    version: Literal["2"]
    datasets: Dict[str, DatasetDefinition] = Field(default_factory=dict)
    checks: Dict[str, CheckDefinition] = Field(default_factory=dict)
    output: List[OutputDefinition] = Field(default_factory=list)
    settings: Optional[SettingsDefinition] = None
    
    model_config = ConfigDict(populate_by_name=True)
