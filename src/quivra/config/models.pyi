"""Type stubs for quivra.config.models module."""

from typing import Any, Literal

from pydantic import BaseModel

from ..memory.models import MemoryConfig
from ..ratelimit.models import RateLimitConfig
from ..sampling import SamplingConfig
from .anomaly import AnomalyDetectionConfig

class ParameterizedMetric(BaseModel):
    """Represents a metric with parameters."""

    name: str
    parameters: dict[str, Any]

class BaseScopeOptions(BaseModel):
    """Base model for scope-specific options with optional column filtering."""

    include_columns: list[str] | None
    exclude_columns: list[str] | None

class FileSource(BaseModel):
    """Configuration for a data source file."""

    path: str
    format: str | None
    name: str | None

class DatabaseSource(BaseModel):
    """Configuration for a database source."""

    connection: str
    query: str
    name: str | None

class JoinRule(BaseModel):
    """Configuration for joining data sources."""

    left: str
    right: str
    on: str | list[str]
    how: Literal["inner", "left", "right", "outer", "cross"]

class DataSourceDefinition(BaseModel):
    """Configuration for a data source."""

    name: str
    files: list[FileSource] | None
    database: DatabaseSource | None
    joins: list[JoinRule] | None

class ColumnMetricRule(BaseModel):
    """Configuration for column-level metrics."""

    columns: list[str]
    metrics: list[str | ParameterizedMetric]

class ThresholdRule(BaseModel):
    """Configuration for threshold validation."""

    metric: str
    column: str | None
    operator: str
    value: float | int | str

class ValidatorConfig(BaseModel):
    """Configuration for a pluggable validator."""

    name: str
    source: str | None
    parameters: dict[str, Any]

class AnalysisTask(BaseModel):
    """Configuration for an analysis task."""

    name: str
    source: str
    metrics: list[str | ParameterizedMetric] | None
    column_metrics: list[ColumnMetricRule] | None
    thresholds: list[ThresholdRule] | None
    validators: list[ValidatorConfig] | None

class DegradationPolicy(BaseModel):
    """Configuration for graceful degradation."""

    enabled: bool
    timeout_ms: int | None
    fallback_value: Any

class DocumentCheck(BaseModel):
    """Configuration for document-level validation checks."""

    field: str
    validator: str
    parameters: dict[str, Any] | None

class DocumentValidation(BaseModel):
    """Configuration for document validation."""

    enabled: bool
    checks: list[DocumentCheck]

class HealthConfig(BaseModel):
    """Configuration for health monitoring."""

    enabled: bool
    endpoint: str | None

class LoggingConfig(BaseModel):
    """Configuration for logging."""

    level: str
    format: str | None

class ConfigMetadata(BaseModel):
    """Metadata about the configuration."""

    version: str
    created: str | None
    updated: str | None

class RuntimeConfig(BaseModel):
    """Runtime behavior configuration."""

    parallel: bool
    max_workers: int | None
    timeout_seconds: int | None
    memory: MemoryConfig | None
    rate_limit: RateLimitConfig | None

class RootConfig(BaseModel):
    """Root configuration model for Quivra."""

    version: str
    sources: list[DataSourceDefinition]
    tasks: list[AnalysisTask]
    outputs: list[dict[str, Any]] | None
    runtime: RuntimeConfig | None
    logging: LoggingConfig | None
    sampling: SamplingConfig | None
    anomaly_detection: AnomalyDetectionConfig | None
    metadata: ConfigMetadata | None
