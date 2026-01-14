"""Type stubs for quivra main module."""

from typing import Any

from .api import ValidationResult as ValidationResult
from .api import validate as validate
from .api import validate_config as validate_config
from .capabilities import ScopeCapability as ScopeCapability
from .config import RootConfig as RootConfig
from .errors import BuilderError as BuilderError
from .errors import ConfigError as ConfigError
from .errors import ConfigParseError as ConfigParseError
from .errors import ConfigValidationError as ConfigValidationError
from .errors import DatabaseConnectionError as DatabaseConnectionError
from .errors import DataIngestError as DataIngestError
from .errors import DataJoinError as DataJoinError
from .errors import DataSourceNotFoundError as DataSourceNotFoundError
from .errors import ExecutionError as ExecutionError
from .errors import ExitCode as ExitCode
from .errors import MetricError as MetricError
from .errors import MetricExecutionError as MetricExecutionError
from .errors import MetricNotFoundError as MetricNotFoundError
from .errors import MetricParameterError as MetricParameterError
from .errors import MetricTimeoutError as MetricTimeoutError
from .errors import OperationCancelledError as OperationCancelledError
from .errors import OutputError as OutputError
from .errors import OutputSerializationError as OutputSerializationError
from .errors import OutputWriteError as OutputWriteError
from .errors import PluginCompatibilityError as PluginCompatibilityError
from .errors import PluginError as PluginError
from .errors import PluginLoadError as PluginLoadError
from .errors import PluginRegistrationError as PluginRegistrationError
from .errors import QueryExecutionError as QueryExecutionError
from .errors import QuivraError as QuivraError
from .errors import RemoteSourceError as RemoteSourceError
from .errors import ResourceExhaustedError as ResourceExhaustedError
from .errors import RetryExhaustedError as RetryExhaustedError
from .errors import S3Error as S3Error
from .errors import SchemaError as SchemaError
from .errors import ScopeConfigError as ScopeConfigError
from .errors import ScopeError as ScopeError
from .errors import ScopeIterationError as ScopeIterationError
from .errors import ThresholdViolationError as ThresholdViolationError
from .errors import TimeoutExpiredError as TimeoutExpiredError
from .errors import UnsupportedFormatError as UnsupportedFormatError
from .errors import ValidationError as ValidationError
from .errors import ViewError as ViewError
from .metric_result import MetricResult as MetricResult
from .registry import register as register
from .resources import CleanupPriority as CleanupPriority
from .resources import CleanupRegistry as CleanupRegistry
from .resources import ManagedDataFrame as ManagedDataFrame
from .resources import ManagedDBConnection as ManagedDBConnection
from .resources import ManagedFileHandle as ManagedFileHandle
from .resources import ManagedResource as ManagedResource
from .resources import ManagedTempDir as ManagedTempDir
from .resources import ManagedTempFile as ManagedTempFile
from .resources import cleanup_registry as cleanup_registry
from .resources import ensure_cleanup as ensure_cleanup
from .scopes.strategies import register_scope as register_scope

__version__: str

__all__ = [
    "validate",
    "validate_config",
    "ValidationResult",
    "RootConfig",
    "QuivraError",
    "ExitCode",
    "ConfigError",
    "ConfigParseError",
    "ConfigValidationError",
    "MetricNotFoundError",
    "DataSourceNotFoundError",
    "DataIngestError",
    "RemoteSourceError",
    "S3Error",
    "DatabaseConnectionError",
    "QueryExecutionError",
    "DataJoinError",
    "SchemaError",
    "UnsupportedFormatError",
    "MetricError",
    "MetricExecutionError",
    "MetricTimeoutError",
    "MetricParameterError",
    "ThresholdViolationError",
    "ScopeError",
    "ScopeConfigError",
    "ScopeIterationError",
    "ViewError",
    "OutputError",
    "OutputWriteError",
    "OutputSerializationError",
    "PluginError",
    "PluginLoadError",
    "PluginRegistrationError",
    "PluginCompatibilityError",
    "ExecutionError",
    "TimeoutExpiredError",
    "OperationCancelledError",
    "RetryExhaustedError",
    "ResourceExhaustedError",
    "ValidationError",
    "BuilderError",
    "register",
    "register_scope",
    "MetricResult",
    "ScopeCapability",
]
