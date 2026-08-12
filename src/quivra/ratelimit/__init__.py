"""
Rate limiting for Quivra data sources.

This package provides rate limiting functionality to throttle requests
to remote data sources (S3, HTTP, databases) and prevent overwhelming
external systems.

Usage:
    from quivra.ratelimit import TokenBucket, RateLimitConfig

    config = RateLimitConfig(requests_per_second=10, burst_size=20)
    limiter = TokenBucket(config)

    async with limiter.acquire():
        # Make rate-limited request
        pass
"""

__all__ = [
    "RateLimitConfig",
    "RateLimitStats",
    "TokenBucket",
]

from quivra.ratelimit.bucket import TokenBucket
from quivra.ratelimit.models import RateLimitConfig, RateLimitStats
