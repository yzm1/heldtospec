"""
Memory configuration models.

Defines Pydantic models for configuring memory limits and monitoring behavior.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MemoryConfig(BaseModel):
    """
    Configuration for memory limits and monitoring.

    Attributes:
        max_memory_mb: Maximum memory usage in MB (None = no limit)
        buffer_mb: Safety buffer to preserve when checking available memory
        check_before_load: Whether to check memory before loading data
        streaming_fallback: Enable streaming mode if memory is insufficient
        gc_threshold_mb: Trigger garbage collection when usage exceeds this
        monitor_interval_sec: Interval for memory monitoring in background (0 = disabled)
        log_usage: Log memory usage at key points
    """

    max_memory_mb: float | None = Field(
        None,
        description="Maximum allowed memory usage in MB (None = unlimited)",
        gt=0,
    )

    buffer_mb: float = Field(
        500,
        description="Safety buffer in MB to preserve when checking available memory",
        ge=0,
    )

    check_before_load: bool = Field(
        True,
        description="Check available memory before loading data",
    )

    streaming_fallback: bool = Field(
        False,
        description="Fall back to streaming mode if memory is insufficient",
    )

    gc_threshold_mb: float | None = Field(
        None,
        description="Trigger garbage collection when usage exceeds this threshold in MB",
        gt=0,
    )

    monitor_interval_sec: float = Field(
        0,
        description="Background memory monitoring interval in seconds (0 = disabled)",
        ge=0,
    )

    log_usage: bool = Field(
        True,
        description="Log memory usage at key execution points",
    )

    @field_validator("max_memory_mb", "gc_threshold_mb")
    @classmethod
    def validate_memory_values(cls, v: float | None) -> float | None:
        """Ensure memory values are reasonable."""
        if v is not None and v > 1024 * 1024:  # 1 TB
            raise ValueError(f"Memory value {v} MB seems unreasonably large")
        return v

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "max_memory_mb": 8192,
                    "buffer_mb": 500,
                    "check_before_load": True,
                    "streaming_fallback": True,
                    "gc_threshold_mb": 6144,
                    "monitor_interval_sec": 5,
                    "log_usage": True,
                }
            ]
        },
    )


class MemoryStats(BaseModel):
    """
    Memory usage statistics snapshot.

    Attributes:
        process_mb: Current process memory usage in MB
        system_total_mb: Total system memory in MB
        system_available_mb: Available system memory in MB
        system_used_mb: Used system memory in MB
        system_percent: Percentage of system memory used
    """

    process_mb: float = Field(description="Current process memory usage in MB")

    system_total_mb: float | None = Field(
        None, description="Total system memory in MB (None if psutil unavailable)"
    )

    system_available_mb: float | None = Field(
        None, description="Available system memory in MB (None if psutil unavailable)"
    )

    system_used_mb: float | None = Field(
        None, description="Used system memory in MB (None if psutil unavailable)"
    )

    system_percent: float | None = Field(
        None,
        description="Percentage of system memory used (None if psutil unavailable)",
    )
