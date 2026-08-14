from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version

try:
    #: Single source of truth: read the version from installed package metadata
    #: rather than repeating the literal here. Three copies of this string used
    #: to exist (here, pyproject.toml, and cli/parser.py); the CLI's drifted to
    #: 0.2.0 while the package shipped 0.3.0 and nothing detected it.
    __version__ = _pkg_version("quivra")
except PackageNotFoundError:  # running from a source tree without an install
    __version__ = "0.0.0.dev0"

from .api import ValidationResult, validate, validate_config
from .capabilities import ScopeCapability
from .config import RootConfig
from .errors import (
    # Builder errors
    BuilderError,
    # Config errors
    ConfigError,
    ConfigParseError,
    ConfigValidationError,
    DatabaseConnectionError,
    # Data ingest errors
    DataIngestError,
    DataJoinError,
    DataSourceNotFoundError,
    # Execution errors
    ExecutionError,
    # Exit codes
    ExitCode,
    # Metric errors
    MetricError,
    MetricExecutionError,
    MetricNotFoundError,
    MetricParameterError,
    MetricTimeoutError,
    OperationCancelledError,
    # Output errors
    OutputError,
    OutputSerializationError,
    OutputWriteError,
    PluginCompatibilityError,
    # Plugin errors
    PluginError,
    PluginLoadError,
    PluginRegistrationError,
    QueryExecutionError,
    # Base exception
    QuivraError,
    RemoteSourceError,
    ResourceExhaustedError,
    RetryExhaustedError,
    S3Error,
    SchemaError,
    ScopeConfigError,
    # Scope errors
    ScopeError,
    ScopeIterationError,
    ThresholdViolationError,
    TimeoutExpiredError,
    UnsupportedFormatError,
    # Validation errors
    ValidationError,
    ViewError,
)
from .metric_result import MetricResult
from .registry import register

# Internal resources - available but not part of public API
from .resources import (
    CleanupPriority,
    CleanupRegistry,
    ManagedDataFrame,
    ManagedDBConnection,
    ManagedFileHandle,
    ManagedResource,
    ManagedTempDir,
    ManagedTempFile,
    cleanup_registry,
    ensure_cleanup,
)
from .scopes.strategies import register_scope

# Public API exports - these are the stable, documented entry points
__all__ = [
    # Core validation API
    "validate",
    "validate_config",
    "ValidationResult",
    # Configuration
    "RootConfig",
    # Errors - Base
    "QuivraError",
    "ExitCode",
    # Errors - Config
    "ConfigError",
    "ConfigParseError",
    "ConfigValidationError",
    "MetricNotFoundError",
    "DataSourceNotFoundError",
    # Errors - Data Ingest
    "DataIngestError",
    "RemoteSourceError",
    "S3Error",
    "DatabaseConnectionError",
    "QueryExecutionError",
    "DataJoinError",
    "SchemaError",
    "UnsupportedFormatError",
    # Errors - Metric
    "MetricError",
    "MetricExecutionError",
    "MetricTimeoutError",
    "MetricParameterError",
    "ThresholdViolationError",
    # Errors - Scope
    "ScopeError",
    "ScopeConfigError",
    "ScopeIterationError",
    "ViewError",
    # Errors - Output
    "OutputError",
    "OutputWriteError",
    "OutputSerializationError",
    # Errors - Plugin
    "PluginError",
    "PluginLoadError",
    "PluginRegistrationError",
    "PluginCompatibilityError",
    # Errors - Execution
    "ExecutionError",
    "TimeoutExpiredError",
    "OperationCancelledError",
    "RetryExhaustedError",
    "ResourceExhaustedError",
    # Errors - Validation
    "ValidationError",
    # Errors - Builder
    "BuilderError",
    # Custom metric authoring
    "register",
    "register_scope",
    "MetricResult",
    "ScopeCapability",
]
