# Security

## Log Redaction

Quivra includes built-in capabilities to redact sensitive information from logs.

### Usage

**CLI**:
Use the `--redact-secrets` flag to enable automatic redaction of common secrets (passwords, tokens, keys).

```bash
quivra -c config.yaml --redact-secrets
```

**Library**:
You can use `RedactingFilter` with Python's standard logging.

```python
import logging
from quivra.redaction import RedactingFilter

logger = logging.getLogger("my_app")
handler = logging.StreamHandler()
handler.addFilter(RedactingFilter())
logger.addHandler(handler)

logger.info("Connecting with password=secret123")
# Output: Connecting with password=[REDACTED]
```

### Supported Patterns
The default redaction filter catches:
- URI passwords (`protocol://user:pass@host`)
- Key/Value pairs for `password`, `token`, `access_key` (e.g., `token=xyz`)
- AWS Secret Access Keys

You can also provide custom patterns:

```python
from quivra.redaction import RedactingFilter, SecretPattern
import re

my_filter = RedactingFilter(
    patterns=[SecretPattern("SSN", re.compile(r"\d{3}-\d{2}-\d{4}"))]
)
```
