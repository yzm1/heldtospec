# --- src/quivra/errors.py ---


class ExitCode:
    """Exit codes for the CLI following semantic conventions."""

    SUCCESS = 0  # All checks passed
    CONFIG_ERROR = 1  # Configuration invalid
    DATA_ERROR = 2  # Data loading failed
    THRESHOLD_VIOLATION = 3  # Quality thresholds exceeded
    METRIC_ERROR = 4  # Metric execution failed
    UNEXPECTED_ERROR = 5  # Unexpected internal error
    PARTIAL_SUCCESS = 6  # Execution completed, but some tasks failed (degradation mode)


class QuivraError(Exception):
    """Base class for all Quivra‐specific exceptions."""

    pass


class ConfigError(QuivraError):
    """Raised when the YAML config has issues or fails logical validation."""

    pass


class DataIngestError(QuivraError):
    """Raised when data ingestion from a file fails."""

    pass


class RemoteSourceError(DataIngestError):
    """Raised when loading data from remote sources (S3, HTTP, etc.) fails.

    This is a more specific error for network/auth issues with remote sources.
    """

    pass


class DataJoinError(QuivraError):
    """Raised when a join operation fails (e.g., missing keys, Polars errors)."""

    pass


class MetricError(QuivraError):
    """Raised by the registry wrapper if a metric's execution fails."""

    pass


class ScopeError(QuivraError):
    """Raised when generating a scope fails or encounters an issue."""

    pass


class BuilderError(QuivraError):
    """Raised for errors specific to the interactive config builder."""

    pass
