# --- src/quivra/errors.py ---
class QuivraError(Exception):
    """Base class for all Quivra‐specific exceptions."""

    pass


class ConfigError(QuivraError):
    """Raised when the YAML config has issues or fails logical validation."""

    pass


class DataIngestError(QuivraError):
    """Raised when data ingestion from a file fails."""

    pass


class DataJoinError(QuivraError):
    """Raised when a join operation fails (e.g., missing keys, Polars errors)."""

    pass


class MetricError(QuivraError):
    """Raised by the registry wrapper if a metric's execution fails."""

    pass


class ViewError(QuivraError):
    """Raised when generating a view fails or encounters an issue."""

    pass


class BuilderError(QuivraError):
    """Raised for errors specific to the interactive config builder."""

    pass
