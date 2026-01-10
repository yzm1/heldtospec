from .api import ValidationResult, validate, validate_config
from .capabilities import ScopeCapability
from .config import RootConfig
from .errors import ConfigError, QuivraError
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

# Public API exports - these are the stable, documented entry points
__all__ = [
    # Core validation API
    "validate",
    "validate_config",
    "ValidationResult",
    # Configuration
    "RootConfig",
    # Errors
    "QuivraError",
    "ConfigError",
    # Custom metric authoring
    "register",
    "MetricResult",
    "ScopeCapability",
]
