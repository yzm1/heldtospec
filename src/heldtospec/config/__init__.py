"""
Configuration system for HeldToSpec.

This package handles parsing, validation, and management of HeldToSpec configuration,
including environment variable substitution and provider-based loading.
"""

from .loader import ConfigLoader
from .models import (
    AnalysisTask,
    BaseScopeOptions,
    ColumnMetricRule,
    ConfigMetadata,
    DatabaseSource,
    DataSourceDefinition,
    DegradationPolicy,
    FileSource,
    JoinRule,
    MetricSpec,
    ParameterizedMetric,
    RootConfig,
    ThresholdRule,
    ValidatorConfig,
)
from .providers import (
    ConfigProvider,
    EnvVarProvider,
    ProviderRegistry,
    get_config,
    get_default_registry,
    register_provider,
    reset_registry,
)
from .utils import substitute_env_vars

__all__ = [
    "AnalysisTask",
    "BaseScopeOptions",
    "ColumnMetricRule",
    "ConfigMetadata",
    "ConfigProvider",
    "DatabaseSource",
    "DataSourceDefinition",
    "DegradationPolicy",
    "EnvVarProvider",
    "FileSource",
    "JoinRule",
    "MetricSpec",
    "ParameterizedMetric",
    "ProviderRegistry",
    "RootConfig",
    "ThresholdRule",
    "ValidatorConfig",
    "ConfigLoader",
    "get_config",
    "get_default_registry",
    "register_provider",
    "reset_registry",
    "substitute_env_vars",
]
