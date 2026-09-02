"""
Rate limiting for HeldToSpec data sources.

This package provides rate limiting functionality to throttle requests
to remote data sources (S3, HTTP, databases) and prevent overwhelming
external systems.

Usage:
    from heldtospec.ratelimit import TokenBucket, RateLimitConfig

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

from heldtospec.ratelimit.bucket import TokenBucket
from heldtospec.ratelimit.models import RateLimitConfig, RateLimitStats
