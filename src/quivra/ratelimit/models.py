"""
Rate limiting configuration models.

Defines Pydantic models for configuring rate limits and throttling behavior.
"""

import math

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RateLimitConfig(BaseModel):
    """
    Configuration for rate limiting data source requests.

    Attributes:
        enabled: Whether rate limiting is enabled
        requests_per_second: Maximum requests per second (None = unlimited)
        burst_size: Maximum burst size (tokens in bucket)
        max_concurrent: Maximum concurrent requests (None = unlimited)
        retry_on_limit: Whether to retry when rate limited
        retry_delay_sec: Initial retry delay in seconds (with exponential backoff)
        max_retries: Maximum number of retry attempts
    """

    enabled: bool = Field(
        True,
        description="Whether rate limiting is enabled",
    )

    requests_per_second: float | None = Field(
        None,
        description="Maximum requests per second (None = unlimited)",
        gt=0,
    )

    burst_size: int | None = Field(
        None,
        description="Maximum burst size / token bucket capacity (None = auto)",
        gt=0,
    )

    max_concurrent: int | None = Field(
        None,
        description="Maximum concurrent requests (None = unlimited)",
        gt=0,
    )

    retry_on_limit: bool = Field(
        True,
        description="Whether to retry when rate limited (429 errors)",
    )

    retry_delay_sec: float = Field(
        1.0,
        description="Initial retry delay in seconds (exponential backoff applied)",
        gt=0,
    )

    max_retries: int = Field(
        3,
        description="Maximum number of retry attempts",
        ge=0,
    )

    @model_validator(mode="after")
    def set_default_burst_size(self) -> "RateLimitConfig":
        """Set default burst size based on requests_per_second if not specified."""
        if self.burst_size is None and self.requests_per_second:
            # Default burst size is 2x the per-second rate
            # A sub-0.5 rate used to truncate to zero, leaving TokenBucket
            # with a capacity it could never refill and making acquire hang.
            self.burst_size = max(1, math.ceil(self.requests_per_second * 2))
        return self

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "enabled": True,
                    "requests_per_second": 100,
                    "burst_size": 200,
                    "max_concurrent": 10,
                    "retry_on_limit": True,
                    "retry_delay_sec": 1.0,
                    "max_retries": 3,
                }
            ]
        },
    )


class RateLimitStats(BaseModel):
    """
    Statistics about rate limiting behavior.

    Attributes:
        total_requests: Total number of requests made
        throttled_count: Number of times requests were throttled
        retry_count: Number of retry attempts
        avg_wait_time_ms: Average wait time in milliseconds
        max_wait_time_ms: Maximum wait time in milliseconds
    """

    total_requests: int = Field(
        default=0,
        description="Total number of requests made",
        ge=0,
    )

    throttled_count: int = Field(
        default=0,
        description="Number of times requests were throttled",
        ge=0,
    )

    retry_count: int = Field(
        default=0,
        description="Number of retry attempts due to rate limits",
        ge=0,
    )

    avg_wait_time_ms: float = Field(
        default=0.0,
        description="Average wait time in milliseconds",
        ge=0,
    )

    max_wait_time_ms: float = Field(
        default=0.0,
        description="Maximum wait time in milliseconds",
        ge=0,
    )
