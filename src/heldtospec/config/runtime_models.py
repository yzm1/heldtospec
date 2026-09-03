"""Runtime-shaped configuration: health endpoint, logging, metadata.

Split out of `models.py`, which reached the maintainability gate's 900-line
limit. These four models describe how a run behaves rather than what it
validates, which makes them the coherent piece to move: nothing in
`AnalysisTask`, `DataSourceDefinition` or the threshold models refers to them.

They are re-exported from `models.py`, so `from heldtospec.config.models import
RuntimeConfig` keeps working.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HealthConfig(BaseModel):
    enabled: bool = Field(
        default=False,
        description="Start the opt-in health and metrics HTTP server for this run.",
    )
    # Port 0 is useful for an OS-assigned test/development port; values outside
    # the TCP range can never bind and should fail during config validation.
    port: int = Field(
        default=8080,
        ge=0,
        le=65535,
        description="TCP port for the health server; zero asks the OS to choose one.",
    )
    # Loopback by default. The health server is opt-in, but when it is enabled
    # "0.0.0.0" publishes /health, /ready and /metrics to every interface the
    # host has, which on a laptop or a shared runner means the network. A
    # container that needs it reachable sets `host: 0.0.0.0` deliberately, and
    # `HealthServer` says so in the log when it does.
    host: str = Field(
        default="127.0.0.1",
        description="Health-server bind address; use 0.0.0.0 only intentionally.",
    )

    model_config = ConfigDict(extra="forbid")


class LoggingConfig(BaseModel):
    """Configuration for application logging."""

    format: Literal["text", "json"] = Field(
        default="text",
        description="Log serialization format.",
    )
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Minimum emitted log severity.",
    )

    @field_validator("level", mode="before")
    @classmethod
    def _normalise_level(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value

    model_config = ConfigDict(extra="forbid")


class ConfigMetadata(BaseModel):
    """User-defined metadata for the configuration.

    Allows storing arbitrary information like version, author, description,
    environment, etc. for documentation and tooling purposes.
    """

    name: str | None = Field(default=None, description="Name of this configuration")
    version: str | None = Field(default=None, description="Version identifier")
    description: str | None = Field(
        default=None, description="Human-readable description"
    )
    author: str | None = Field(default=None, description="Author or team name")
    environment: str | None = Field(
        default=None, description="Target environment (e.g., dev, staging, prod)"
    )
    tags: list[str] = Field(
        default_factory=list, description="Arbitrary tags for categorization"
    )
    custom: dict[str, Any] = Field(
        default_factory=dict, description="Additional custom metadata"
    )

    model_config = ConfigDict(extra="allow")


class RuntimeConfig(BaseModel):
    """
    Runtime configuration for execution behavior.

    Attributes:
        health: Health check configuration
        logging: Logging configuration
    """

    health: HealthConfig = Field(
        default_factory=HealthConfig,
        description="Opt-in health-server configuration.",
    )
    logging: LoggingConfig = Field(
        default_factory=LoggingConfig,
        description="Log level and serialization settings.",
    )
    model_config = ConfigDict(extra="forbid")
