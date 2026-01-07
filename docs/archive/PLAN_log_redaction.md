# Design: Log Redaction

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra may inadvertently log sensitive information:

1. **Connection strings** - Database URLs may contain passwords
2. **API keys** - Headers or URLs may include API keys
3. **Environment variables** - Expanded env vars may contain secrets
4. **File paths** - May reveal internal infrastructure details
5. **Data samples** - Error messages may include PII from data

## 2. Goals

- **G1**: Automatically redact known secret patterns (passwords, keys, tokens)
- **G2**: Redact secrets in connection strings (PostgreSQL, MySQL, etc.)
- **G3**: Provide configurable redaction patterns
- **G4**: Never log actual data values in error messages
- **G5**: Maintain log usefulness while protecting secrets

## 3. Non-Goals

- **NG1**: Encryption at rest (OS/infrastructure concern)
- **NG2**: Data masking in output reports (separate feature)
- **NG3**: GDPR/PII compliance automation

## 4. Technical Design

### 4.1 Redaction Strategy

We'll use pattern-based redaction with multiple layers:

1. **Known secret patterns** - API keys, tokens, passwords
2. **URL credential redaction** - `user:pass@host` → `user:***@host`
3. **Environment variable values** - From sensitive env var names
4. **Custom patterns** - User-defined regex patterns

### 4.2 Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                     LogRedactor                             │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  - patterns: List[RedactionPattern]                     │ │
│  │  - env_var_names: Set[str]                              │ │
│  │  - replacement: str = "***REDACTED***"                  │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              RedactingLogHandler                        │ │
│  │  - wraps standard logging handler                       │ │
│  │  - applies redaction before emit                        │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.3 Built-in Redaction Patterns

| Pattern Name | Example Input | Redacted Output |
|--------------|---------------|-----------------|
| PostgreSQL URL | `postgresql://user:secret@host/db` | `postgresql://user:***@host/db` |
| MySQL URL | `mysql://root:password123@host/db` | `mysql://root:***@host/db` |
| AWS Access Key | `AKIA1234567890ABCDEF` | `***REDACTED***` |
| AWS Secret Key | `wJalrXUtnFEMI/K7MDENG...` | `***REDACTED***` |
| API Key header | `Authorization: Bearer sk-...` | `Authorization: Bearer ***` |
| Generic password | `password=MySecret123` | `password=***` |
| Token parameter | `?token=abc123def456` | `?token=***` |

### 4.4 Configuration Schema

```yaml
# quivra.yaml
runtime:
  logging:
    redaction:
      enabled: true
      replacement: "***REDACTED***"
      
      # Environment variables to redact values of
      sensitive_env_vars:
        - DATABASE_PASSWORD
        - API_KEY
        - AWS_SECRET_ACCESS_KEY
        - QUIVRA_DB_PASSWORD
      
      # Custom patterns (regex)
      patterns:
        - name: internal_token
          pattern: "internal-token-[a-f0-9]{32}"
        - name: ssn
          pattern: "\\d{3}-\\d{2}-\\d{4}"
```

### 4.5 Core Components

#### 4.5.1 RedactionPattern

```python
# src/quivra/redact.py

import re
from dataclasses import dataclass, field
from typing import List, Set, Pattern
import os

@dataclass
class RedactionPattern:
    """A pattern for redacting sensitive data."""
    
    name: str
    pattern: Pattern[str]
    replacement: str = "***REDACTED***"
    
    @classmethod
    def from_regex(cls, name: str, regex: str, replacement: str = "***REDACTED***"):
        return cls(name=name, pattern=re.compile(regex, re.IGNORECASE), replacement=replacement)


# Built-in patterns
BUILTIN_PATTERNS: List[RedactionPattern] = [
    # URL credentials (user:password@host)
    RedactionPattern.from_regex(
        "url_credentials",
        r"(://[^:]+:)([^@]+)(@)",
        r"\1***\3",
    ),
    
    # AWS Access Key ID
    RedactionPattern.from_regex(
        "aws_access_key",
        r"(AKIA[A-Z0-9]{16})",
        "***AWS_KEY***",
    ),
    
    # AWS Secret Key (base64-ish, 40 chars)
    RedactionPattern.from_regex(
        "aws_secret_key",
        r"([A-Za-z0-9/+=]{40})",
        "***AWS_SECRET***",
    ),
    
    # Generic API keys
    RedactionPattern.from_regex(
        "api_key_param",
        r"([?&](?:api_?key|token|secret|password)=)([^&\s]+)",
        r"\1***",
    ),
    
    # Bearer tokens
    RedactionPattern.from_regex(
        "bearer_token",
        r"(Bearer\s+)([A-Za-z0-9._-]+)",
        r"\1***",
    ),
    
    # Password in key=value
    RedactionPattern.from_regex(
        "password_kv",
        r"(password\s*[=:]\s*)([^\s,;]+)",
        r"\1***",
    ),
    
    # Secret in key=value
    RedactionPattern.from_regex(
        "secret_kv",
        r"(secret\s*[=:]\s*)([^\s,;]+)",
        r"\1***",
    ),
]
```

#### 4.5.2 LogRedactor Class

```python
# src/quivra/redact.py (continued)

@dataclass
class LogRedactor:
    """Redacts sensitive information from log messages."""
    
    patterns: List[RedactionPattern] = field(default_factory=lambda: BUILTIN_PATTERNS.copy())
    sensitive_env_vars: Set[str] = field(default_factory=set)
    enabled: bool = True
    
    def __post_init__(self):
        # Cache env var values for redaction
        self._env_values: Set[str] = set()
        for var_name in self.sensitive_env_vars:
            value = os.environ.get(var_name)
            if value and len(value) >= 4:  # Only redact non-trivial values
                self._env_values.add(value)
    
    def add_pattern(self, name: str, regex: str, replacement: str = "***REDACTED***"):
        """Add a custom redaction pattern."""
        self.patterns.append(RedactionPattern.from_regex(name, regex, replacement))
    
    def redact(self, message: str) -> str:
        """Apply all redaction patterns to a message."""
        if not self.enabled:
            return message
        
        result = message
        
        # Apply regex patterns
        for pattern in self.patterns:
            result = pattern.pattern.sub(pattern.replacement, result)
        
        # Redact known env var values
        for value in self._env_values:
            if value in result:
                result = result.replace(value, "***ENV_VALUE***")
        
        return result
    
    @classmethod
    def from_config(cls, config: dict) -> "LogRedactor":
        """Create redactor from config."""
        logging_config = config.get("runtime", {}).get("logging", {})
        redaction_config = logging_config.get("redaction", {})
        
        redactor = cls(
            enabled=redaction_config.get("enabled", True),
            sensitive_env_vars=set(redaction_config.get("sensitive_env_vars", [
                "DATABASE_PASSWORD",
                "API_KEY", 
                "AWS_SECRET_ACCESS_KEY",
            ])),
        )
        
        # Add custom patterns
        for pattern in redaction_config.get("patterns", []):
            redactor.add_pattern(
                pattern["name"],
                pattern["pattern"],
                pattern.get("replacement", "***REDACTED***"),
            )
        
        return redactor
```

#### 4.5.3 Redacting Log Handler

```python
# src/quivra/log.py

import logging
from quivra.redact import LogRedactor

class RedactingHandler(logging.Handler):
    """Logging handler that redacts sensitive info before emitting."""
    
    def __init__(self, target_handler: logging.Handler, redactor: LogRedactor):
        super().__init__()
        self.target_handler = target_handler
        self.redactor = redactor
    
    def emit(self, record: logging.LogRecord):
        # Redact the message
        record.msg = self.redactor.redact(str(record.msg))
        
        # Redact args if present
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self.redactor.redact(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            else:
                record.args = tuple(
                    self.redactor.redact(str(arg)) if isinstance(arg, str) else arg
                    for arg in record.args
                )
        
        self.target_handler.emit(record)


def configure_redacting_logging(redactor: LogRedactor | None = None):
    """Configure logging with redaction."""
    if redactor is None:
        redactor = LogRedactor()
    
    root_logger = logging.getLogger()
    
    # Wrap existing handlers
    new_handlers = []
    for handler in root_logger.handlers:
        if not isinstance(handler, RedactingHandler):
            new_handlers.append(RedactingHandler(handler, redactor))
        else:
            new_handlers.append(handler)
    
    root_logger.handlers = new_handlers
```

### 4.6 Integration Points

```python
# src/quivra/cli/main.py

from quivra.log import configure_redacting_logging
from quivra.redact import LogRedactor

@app.command()
def run(config_path: Path, ...):
    config = load_config(config_path)
    
    # Configure redacting logging early
    redactor = LogRedactor.from_config(config)
    configure_redacting_logging(redactor)
    
    # Now all logging is redacted
    log.info(f"Connecting to {database_url}")  # Password redacted
```

### 4.7 Testing Redaction

```python
# tests/unit/test_redact.py

def test_postgresql_url_redaction():
    redactor = LogRedactor()
    
    url = "postgresql://admin:SuperSecret123@db.example.com/mydb"
    redacted = redactor.redact(url)
    
    assert "SuperSecret123" not in redacted
    assert "***" in redacted
    assert "admin" in redacted  # Username preserved
    assert "db.example.com" in redacted  # Host preserved
```

## 5. Implementation Plan

### Phase 1: Core Redaction Infrastructure (Must)
1. Create `src/quivra/redact.py` with RedactionPattern
2. Implement LogRedactor with built-in patterns
3. Add URL credential redaction

### Phase 2: Logging Integration (Must)
4. Create RedactingHandler wrapper
5. Integrate with logging configuration
6. Test redaction in log output

### Phase 3: Configuration (Should)
7. Add `runtime.logging.redaction` config schema
8. Support custom patterns from config
9. Support sensitive env var list

### Phase 4: Extended Patterns (Should)
10. Add AWS key patterns
11. Add common API key patterns
12. Add bearer token patterns

## 6. Testing Strategy

### Unit Tests
- Test each built-in pattern
- Test custom pattern addition
- Test env var value redaction
- Test edge cases (overlapping patterns, empty strings)

### Integration Tests
- Configure redactor, emit logs, verify redaction
- Test with real-world connection strings
- Test that useful info is preserved

### Security Review
- Verify no secrets leak in error messages
- Verify redaction in exception tracebacks
- Test with production-like secrets

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Over-redaction (false positives) | Medium | Tune patterns, test thoroughly |
| Under-redaction (secrets leak) | High | Default to stricter patterns |
| Performance impact on logging | Low | Compile patterns once, cache |
| Complex patterns hard to maintain | Low | Document patterns, test coverage |

## 8. Security Considerations

1. **Redaction is defense-in-depth** - Don't rely solely on it
2. **Logs should still be access-controlled** - Redaction doesn't replace ACLs
3. **Test with real secret patterns** - Don't just test placeholders
4. **Audit custom patterns** - User patterns may be insufficient

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.6.1 | Create `src/quivra/redact.py` with RedactionPattern | Medium | Must |
| 17.6.2 | Implement LogRedactor with pattern application | Medium | Must |
| 17.6.3 | Add URL credential redaction pattern | Low | Must |
| 17.6.4 | Add AWS access key redaction patterns | Low | Should |
| 17.6.5 | Add API key and token redaction patterns | Low | Should |
| 17.6.6 | Add password/secret key-value patterns | Low | Should |
| 17.6.7 | Implement RedactingHandler for logging | Medium | Must |
| 17.6.8 | Integrate redactor with logging configuration | Medium | Must |
| 17.6.9 | Add `runtime.logging.redaction` config schema | Low | Should |
| 17.6.10 | Support custom patterns from config | Medium | Should |
| 17.6.11 | Support sensitive env var list | Low | Should |
| 17.6.12 | Write unit tests for redaction patterns | Medium | Must |
| 17.6.13 | Write integration tests for log redaction | Medium | Should |
| 17.6.14 | Document log redaction configuration | Low | Should |
