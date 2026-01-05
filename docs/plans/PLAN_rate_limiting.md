# Design: Rate Limiting for Remote Sources

**Status**: Draft  
**Priority**: Could  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra has no rate limiting for remote data sources:

1. **API rate limit violations** - HTTP sources may block excessive requests
2. **Database connection storms** - Too many concurrent queries can overwhelm DBs
3. **Cloud cost spikes** - Excessive S3 requests increase costs
4. **No throttling** - Parallel operations may exceed provider limits
5. **No backpressure** - No mechanism to slow down when limits approach

## 2. Goals

- **G1**: Configurable rate limits per source type (HTTP, S3, database)
- **G2**: Respect `Retry-After` headers from rate limit responses
- **G3**: Token bucket algorithm for smooth rate limiting
- **G4**: Configurable concurrent connection limits
- **G5**: Rate limit sharing across sources of same type

## 3. Non-Goals

- **NG1**: Global rate limiting across Quivra instances
- **NG2**: Cost tracking/budgeting
- **NG3**: Complex traffic shaping algorithms

## 4. Technical Design

### 4.1 Rate Limiting Strategies

| Strategy | Description | Use Case |
|----------|-------------|----------|
| Token Bucket | Smooth rate with burst | API calls |
| Fixed Window | Simple per-second limit | Database queries |
| Concurrent Limit | Max parallel connections | Connection pools |

### 4.2 Configuration Schema

```yaml
# quivra.yaml
runtime:
  rate_limits:
    # HTTP/HTTPS sources
    http:
      requests_per_second: 10
      max_concurrent: 5
      burst_size: 20  # Allow short bursts
    
    # S3 sources
    s3:
      requests_per_second: 100
      max_concurrent: 10
    
    # Database sources
    database:
      queries_per_second: 50
      max_concurrent: 5

# Per-source overrides
sources:
  - name: rate_limited_api
    path: https://api.example.com/data
    rate_limit:
      requests_per_second: 2
      max_concurrent: 1
```

### 4.3 Core Components

#### 4.3.1 RateLimitConfig

```python
# src/quivra/ratelimit.py

from dataclasses import dataclass
from typing import Optional
import time
import threading

@dataclass
class RateLimitConfig:
    """Rate limiting configuration."""
    
    requests_per_second: float = 10.0
    max_concurrent: int = 5
    burst_size: Optional[int] = None  # Defaults to 2x rps
    
    def __post_init__(self):
        if self.burst_size is None:
            self.burst_size = int(self.requests_per_second * 2)
    
    @classmethod
    def from_config(cls, config: dict, source_type: str) -> "RateLimitConfig":
        limits = config.get("runtime", {}).get("rate_limits", {})
        type_config = limits.get(source_type, {})
        
        return cls(
            requests_per_second=type_config.get("requests_per_second", 10.0),
            max_concurrent=type_config.get("max_concurrent", 5),
            burst_size=type_config.get("burst_size"),
        )
```

#### 4.3.2 Token Bucket Rate Limiter

```python
# src/quivra/ratelimit.py (continued)

class TokenBucket:
    """Token bucket rate limiter."""
    
    def __init__(
        self,
        rate: float,  # tokens per second
        capacity: int,  # max tokens (burst size)
    ):
        self.rate = rate
        self.capacity = capacity
        self._tokens = capacity
        self._last_update = time.monotonic()
        self._lock = threading.Lock()
    
    def acquire(self, tokens: int = 1, timeout: Optional[float] = None) -> bool:
        """Acquire tokens, blocking if necessary."""
        deadline = time.monotonic() + timeout if timeout else float('inf')
        
        while True:
            with self._lock:
                self._refill()
                
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return True
                
                if time.monotonic() >= deadline:
                    return False
                
                # Calculate wait time for tokens
                tokens_needed = tokens - self._tokens
                wait_time = tokens_needed / self.rate
            
            # Wait outside lock
            actual_wait = min(wait_time, deadline - time.monotonic())
            if actual_wait <= 0:
                return False
            time.sleep(actual_wait)
    
    def _refill(self):
        """Refill tokens based on elapsed time."""
        now = time.monotonic()
        elapsed = now - self._last_update
        self._tokens = min(
            self.capacity,
            self._tokens + elapsed * self.rate
        )
        self._last_update = now
```

#### 4.3.3 Concurrent Limiter (Semaphore)

```python
# src/quivra/ratelimit.py (continued)

from contextlib import contextmanager

class ConcurrentLimiter:
    """Limits concurrent operations."""
    
    def __init__(self, max_concurrent: int):
        self._semaphore = threading.Semaphore(max_concurrent)
        self._current = 0
        self._lock = threading.Lock()
    
    @contextmanager
    def acquire(self, timeout: Optional[float] = None):
        """Context manager for concurrent operation."""
        acquired = self._semaphore.acquire(timeout=timeout)
        if not acquired:
            raise RateLimitExceeded("Concurrent limit reached")
        
        with self._lock:
            self._current += 1
        
        try:
            yield
        finally:
            with self._lock:
                self._current -= 1
            self._semaphore.release()
    
    @property
    def current_count(self) -> int:
        with self._lock:
            return self._current


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded."""
    pass
```

#### 4.3.4 Combined Rate Limiter

```python
# src/quivra/ratelimit.py (continued)

class RateLimiter:
    """Combined rate and concurrent limiter."""
    
    def __init__(self, config: RateLimitConfig):
        self.config = config
        self._bucket = TokenBucket(
            rate=config.requests_per_second,
            capacity=config.burst_size,
        )
        self._concurrent = ConcurrentLimiter(config.max_concurrent)
    
    @contextmanager
    def acquire(self, timeout: Optional[float] = None):
        """Acquire rate limit permission."""
        # First check concurrent limit
        with self._concurrent.acquire(timeout):
            # Then acquire token
            if not self._bucket.acquire(timeout=timeout):
                raise RateLimitExceeded("Rate limit exceeded")
            yield
    
    def handle_retry_after(self, retry_after: int):
        """Handle Retry-After header from server."""
        # Could implement adaptive rate reduction here
        pass


# Global rate limiter registry
_rate_limiters: dict[str, RateLimiter] = {}
_limiter_lock = threading.Lock()

def get_rate_limiter(source_type: str, config: RateLimitConfig) -> RateLimiter:
    """Get or create rate limiter for source type."""
    with _limiter_lock:
        if source_type not in _rate_limiters:
            _rate_limiters[source_type] = RateLimiter(config)
        return _rate_limiters[source_type]
```

### 4.4 Integration with HTTP Client

```python
# src/quivra/ingest/http.py

import httpx
from quivra.ratelimit import get_rate_limiter, RateLimitConfig

def fetch_with_rate_limit(
    url: str,
    rate_config: RateLimitConfig,
) -> httpx.Response:
    """Fetch URL with rate limiting."""
    
    limiter = get_rate_limiter("http", rate_config)
    
    with limiter.acquire(timeout=30.0):
        response = httpx.get(url)
        
        # Handle rate limit response
        if response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            limiter.handle_retry_after(retry_after)
            raise RateLimitExceeded(f"Server rate limited, retry after {retry_after}s")
        
        return response
```

### 4.5 Integration with S3

```python
# src/quivra/ingest/s3.py

from quivra.ratelimit import get_rate_limiter, RateLimitConfig

def fetch_s3_with_rate_limit(
    path: str,
    rate_config: RateLimitConfig,
) -> bytes:
    """Fetch S3 object with rate limiting."""
    
    limiter = get_rate_limiter("s3", rate_config)
    
    with limiter.acquire(timeout=60.0):
        # Actual S3 fetch via Polars or boto3
        return pl.read_parquet(path).to_arrow().to_pylist()
```

### 4.6 CLI Integration

```bash
# Use default rate limits
quivra run config.yaml

# Override HTTP rate limit
quivra run config.yaml --http-rps 5

# Disable rate limiting (not recommended)
quivra run config.yaml --no-rate-limit
```

### 4.7 Rate Limit Metrics

```yaml
# Included in validation result
rate_limit_metrics:
  http:
    total_requests: 150
    rate_limited_waits: 5
    average_wait_ms: 120
    peak_concurrent: 5
  s3:
    total_requests: 10
    rate_limited_waits: 0
    average_wait_ms: 0
    peak_concurrent: 2
```

## 5. Implementation Plan

### Phase 1: Core Rate Limiting (Should)
1. Create `src/quivra/ratelimit.py` with RateLimitConfig
2. Implement TokenBucket algorithm
3. Implement ConcurrentLimiter

### Phase 2: Combined Limiter (Should)
4. Implement RateLimiter combining both
5. Create global limiter registry
6. Add configuration support

### Phase 3: Integration (Should)
7. Integrate with HTTP client
8. Integrate with S3 operations
9. Handle Retry-After headers

### Phase 4: Metrics (Could)
10. Track rate limit metrics
11. Add to validation results
12. Add CLI overrides

## 6. Testing Strategy

### Unit Tests
- Test TokenBucket refill logic
- Test concurrent limiter
- Test timeout behavior

### Integration Tests
- Mock rate-limited endpoints
- Test burst handling
- Test Retry-After handling

### Load Tests
- Verify rate is enforced
- Test under contention
- Measure accuracy

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Rate limiting adds latency | Medium | Only enable when needed |
| Token bucket clock drift | Low | Use monotonic clock |
| Limiter not shared across processes | Medium | Document limitation |

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.11.1 | Create `src/quivra/ratelimit.py` with RateLimitConfig | Low | Should |
| 17.11.2 | Implement TokenBucket rate limiter | Medium | Should |
| 17.11.3 | Implement ConcurrentLimiter (semaphore) | Low | Should |
| 17.11.4 | Implement combined RateLimiter | Medium | Should |
| 17.11.5 | Create global rate limiter registry | Low | Should |
| 17.11.6 | Add `runtime.rate_limits` config schema | Low | Should |
| 17.11.7 | Add per-source rate limit overrides | Medium | Could |
| 17.11.8 | Integrate with HTTP client | Medium | Should |
| 17.11.9 | Integrate with S3 operations | Medium | Could |
| 17.11.10 | Handle Retry-After headers | Low | Should |
| 17.11.11 | Add rate limit metrics tracking | Low | Could |
| 17.11.12 | Add `--http-rps` CLI flag | Low | Could |
| 17.11.13 | Write unit tests for rate limiting | Medium | Should |
| 17.11.14 | Document rate limiting configuration | Low | Should |
