# Design: Retry Logic

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra currently has no retry logic for transient failures:

1. **Network blips** - Temporary S3 or HTTP errors cause immediate failure
2. **Database connection drops** - Transient connection issues fail the run
3. **Rate limiting** - API rate limits (429) are not handled gracefully
4. **No backoff** - Failed retries could hammer struggling services
5. **Inconsistent behavior** - Same config may pass or fail based on timing

## 2. Goals

- **G1**: Automatic retry with exponential backoff for transient errors
- **G2**: Configurable retry counts and delays
- **G3**: Classify errors as retryable vs non-retryable
- **G4**: Log retry attempts with clear messaging
- **G5**: Support jitter to prevent thundering herd

## 3. Non-Goals

- **NG1**: Circuit breaker pattern (v2 scope)
- **NG2**: Retry across process restarts
- **NG3**: Distributed retry coordination

## 4. Technical Design

### 4.1 Retry Strategy

We'll implement exponential backoff with jitter:

```
delay = min(base_delay * (2 ** attempt) + random_jitter, max_delay)
```

Example progression (base=1s, max=60s):
- Attempt 1: 1s + jitter
- Attempt 2: 2s + jitter
- Attempt 3: 4s + jitter
- Attempt 4: 8s + jitter
- Attempt 5: 16s + jitter

### 4.2 Retryable vs Non-Retryable Errors

| Error Type | Retryable | Rationale |
|------------|-----------|-----------|
| Connection timeout | ✅ Yes | Transient network issue |
| Read timeout | ✅ Yes | Transient network issue |
| HTTP 429 (Rate limit) | ✅ Yes | Wait and retry |
| HTTP 500, 502, 503, 504 | ✅ Yes | Server-side transient |
| HTTP 404 (Not found) | ❌ No | Resource doesn't exist |
| HTTP 403 (Forbidden) | ❌ No | Permission issue |
| File not found | ❌ No | Local file doesn't exist |
| Config validation error | ❌ No | User error |
| Database auth error | ❌ No | Credential issue |
| Database query syntax | ❌ No | Query error |

### 4.3 Configuration Schema

```yaml
# quivra.yaml
runtime:
  retry:
    enabled: true
    max_attempts: 3        # Total attempts (1 = no retry)
    base_delay: 1.0        # Initial delay in seconds
    max_delay: 60.0        # Maximum delay cap
    exponential_base: 2    # Backoff multiplier
    jitter: 0.5            # Random jitter factor (0-1)
    
# Per-source overrides
sources:
  - name: flaky_api
    type: csv
    path: https://flaky-api.example.com/data.csv
    retry:
      max_attempts: 5
      base_delay: 2.0
```

### 4.4 Core Components

#### 4.4.1 RetryConfig Class

```python
# src/quivra/retry.py

import random
import time
from dataclasses import dataclass, field
from typing import Callable, TypeVar, Set, Type
from functools import wraps
import logging

log = logging.getLogger(__name__)

T = TypeVar("T")

@dataclass
class RetryConfig:
    """Configuration for retry behavior."""
    
    enabled: bool = True
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: float = 0.5
    
    # Exceptions that should trigger retry
    retryable_exceptions: Set[Type[Exception]] = field(default_factory=lambda: {
        ConnectionError,
        TimeoutError,
    })
    
    def calculate_delay(self, attempt: int) -> float:
        """Calculate delay for given attempt (0-indexed)."""
        base = self.base_delay * (self.exponential_base ** attempt)
        jitter_amount = base * self.jitter * random.random()
        return min(base + jitter_amount, self.max_delay)
    
    @classmethod
    def from_config(cls, config: dict) -> "RetryConfig":
        retry = config.get("runtime", {}).get("retry", {})
        return cls(
            enabled=retry.get("enabled", True),
            max_attempts=retry.get("max_attempts", 3),
            base_delay=retry.get("base_delay", 1.0),
            max_delay=retry.get("max_delay", 60.0),
            exponential_base=retry.get("exponential_base", 2.0),
            jitter=retry.get("jitter", 0.5),
        )


class RetryableError(Exception):
    """Marker exception for retryable errors."""
    pass


class NonRetryableError(Exception):
    """Marker exception for non-retryable errors."""
    pass
```

#### 4.4.2 Retry Decorator

```python
# src/quivra/retry.py (continued)

def with_retry(
    config: RetryConfig | None = None,
    on_retry: Callable[[int, Exception], None] | None = None,
):
    """Decorator to add retry logic to a function."""
    
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            retry_config = config or RetryConfig()
            
            if not retry_config.enabled:
                return func(*args, **kwargs)
            
            last_exception: Exception | None = None
            
            for attempt in range(retry_config.max_attempts):
                try:
                    return func(*args, **kwargs)
                    
                except NonRetryableError:
                    raise  # Don't retry
                    
                except Exception as e:
                    last_exception = e
                    
                    # Check if retryable
                    is_retryable = (
                        isinstance(e, RetryableError) or
                        any(isinstance(e, exc) for exc in retry_config.retryable_exceptions)
                    )
                    
                    if not is_retryable:
                        raise
                    
                    # Last attempt - don't delay, just raise
                    if attempt == retry_config.max_attempts - 1:
                        raise
                    
                    delay = retry_config.calculate_delay(attempt)
                    
                    log.warning(
                        f"Attempt {attempt + 1}/{retry_config.max_attempts} failed: {e}. "
                        f"Retrying in {delay:.1f}s..."
                    )
                    
                    if on_retry:
                        on_retry(attempt, e)
                    
                    time.sleep(delay)
            
            # Should never reach here, but satisfy type checker
            raise last_exception  # type: ignore
        
        return wrapper
    return decorator
```

#### 4.4.3 Context Manager for Retry

```python
# src/quivra/retry.py (continued)

from contextlib import contextmanager

@contextmanager
def retry_context(
    config: RetryConfig | None = None,
    operation: str = "operation",
):
    """Context manager for retry with custom logic."""
    
    retry_config = config or RetryConfig()
    
    for attempt in range(retry_config.max_attempts):
        try:
            yield attempt
            return  # Success, exit context
            
        except NonRetryableError:
            raise
            
        except Exception as e:
            is_retryable = (
                isinstance(e, RetryableError) or
                any(isinstance(e, exc) for exc in retry_config.retryable_exceptions)
            )
            
            if not is_retryable or attempt == retry_config.max_attempts - 1:
                raise
            
            delay = retry_config.calculate_delay(attempt)
            log.warning(
                f"{operation} attempt {attempt + 1}/{retry_config.max_attempts} "
                f"failed: {e}. Retrying in {delay:.1f}s..."
            )
            time.sleep(delay)
```

### 4.5 HTTP Error Classification

```python
# src/quivra/ingest/http.py

import httpx
from quivra.retry import RetryableError, NonRetryableError

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404, 405, 410}

def classify_http_error(response: httpx.Response) -> Exception:
    """Classify HTTP error as retryable or not."""
    
    if response.status_code in RETRYABLE_STATUS_CODES:
        return RetryableError(
            f"HTTP {response.status_code}: {response.reason_phrase}"
        )
    elif response.status_code in NON_RETRYABLE_STATUS_CODES:
        return NonRetryableError(
            f"HTTP {response.status_code}: {response.reason_phrase}"
        )
    else:
        return httpx.HTTPStatusError(
            f"HTTP {response.status_code}",
            request=response.request,
            response=response,
        )
```

### 4.6 Integration with Ingest

```python
# src/quivra/ingest/remote.py

from quivra.retry import with_retry, RetryConfig

@with_retry()
def fetch_remote_csv(url: str, retry_config: RetryConfig) -> pl.LazyFrame:
    """Fetch CSV from URL with retry."""
    response = httpx.get(url)
    
    if not response.is_success:
        raise classify_http_error(response)
    
    return pl.scan_csv(io.BytesIO(response.content))
```

### 4.7 CLI Integration

```bash
# Use config file retry settings
quivra run config.yaml

# Override retry attempts
quivra run config.yaml --retries 5

# Disable retry
quivra run config.yaml --no-retry
```

### 4.8 Logging Output

```
[WARN] Attempt 1/3 failed: Connection timeout to s3://bucket/file.parquet. Retrying in 1.2s...
[WARN] Attempt 2/3 failed: Connection timeout to s3://bucket/file.parquet. Retrying in 2.8s...
[INFO] Attempt 3/3 succeeded.
```

## 5. Implementation Plan

### Phase 1: Core Retry Infrastructure (Must)
1. Create `src/quivra/retry.py` with RetryConfig
2. Implement `with_retry` decorator
3. Implement `retry_context` context manager

### Phase 2: Error Classification (Must)
4. Define RetryableError and NonRetryableError
5. Classify HTTP status codes
6. Classify database errors

### Phase 3: Configuration (Should)
7. Add `runtime.retry` config schema
8. Add per-source retry overrides
9. Add CLI retry flags

### Phase 4: Integration (Should)
10. Integrate with HTTP file loading
11. Integrate with S3 file loading
12. Integrate with database queries

## 6. Testing Strategy

### Unit Tests
- Test exponential backoff calculation
- Test jitter adds randomness
- Test max_delay cap
- Test error classification

### Integration Tests
- Mock flaky endpoint, verify retry succeeds
- Verify non-retryable errors fail immediately
- Test retry exhaustion logs

### Chaos Testing
- Inject random failures, verify recovery
- Test under network partition simulation

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Retry extends total time significantly | Medium | Max delay cap, configurable |
| Retry masks real errors | Medium | Log every retry attempt |
| Thundering herd on service recovery | Low | Jitter prevents synchronized retries |

## 8. Open Questions

1. Should we support `Retry-After` header from 429 responses?
2. Should we emit metrics/events for monitoring retry rates?
3. Should we support custom retry predicates?

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.5.1 | Create `src/quivra/retry.py` with RetryConfig | Medium | Must |
| 17.5.2 | Implement exponential backoff with jitter | Low | Must |
| 17.5.3 | Implement `with_retry` decorator | Medium | Must |
| 17.5.4 | Implement `retry_context` context manager | Medium | Should |
| 17.5.5 | Define RetryableError and NonRetryableError exceptions | Low | Must |
| 17.5.6 | Classify HTTP status codes for retry | Low | Must |
| 17.5.7 | Classify database errors for retry | Low | Should |
| 17.5.8 | Add `runtime.retry` config schema | Low | Must |
| 17.5.9 | Add per-source retry overrides | Medium | Should |
| 17.5.10 | Add `--retries` and `--no-retry` CLI flags | Low | Should |
| 17.5.11 | Integrate retry with HTTP file loading | Medium | Must |
| 17.5.12 | Integrate retry with S3 file loading | Medium | Should |
| 17.5.13 | Integrate retry with database queries | Medium | Should |
| 17.5.14 | Support `Retry-After` header from 429 responses | Low | Could |
| 17.5.15 | Write unit tests for retry logic | Medium | Must |
| 17.5.16 | Document retry configuration | Low | Should |
