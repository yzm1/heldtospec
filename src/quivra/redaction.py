import logging
import re
from dataclasses import dataclass
from typing import Pattern


@dataclass
class SecretPattern:
    """Defines a regex pattern to identify and redaction secrets."""

    name: str
    pattern: Pattern
    replacement: str = "[REDACTED]"


# Common regex patterns for secrets
# Note: These are heuristics and may not catch everything.
# 1. Generic URI password: scheme://user:password@host
#    Group 1: scheme://
#    Group 2: user
#    Group 3: :
#    Group 4: password (capture this)
#    Group 5: @
URI_PASSWORD_PATTERN = re.compile(
    r"(?P<prefix>\w+://[^/:\s]+:)(?P<secret>[^/@\s]+)(?P<suffix>@)", re.IGNORECASE
)

# 2. AWS Key ID (AKIA...) - Usually public but good to flag or partial redact?
# actually Secret Key is the sensitive one, but Key ID is often redacted too in strict envs.
# Let's target AWS Secret Access Key: 40 chars, often base64-ish
AWS_SECRET_KEY_PATTERN = re.compile(
    r"(?P<prefix>aws_secret_access_key\s*=\s*)(?P<secret>[A-Za-z0-9/+=]{40})",
    re.IGNORECASE,
)

# 3. Generic "password=" or "secret=" kv pairs
KV_PASSWORD_PATTERN = re.compile(
    r"(?P<prefix>(?:password|secret|token|api_key)\s*[=:]\s*)(?P<secret>[^\s,;'\"]+)",
    re.IGNORECASE,
)

DEFAULT_PATTERNS = [
    SecretPattern("URI_PASSWORD", URI_PASSWORD_PATTERN),
    # AWS_SECRET_KEY, KV_PASSWORD etc can be added.
    # Caution with KV as it might match "secret=true" which isn't a secret.
    # Let's keep it minimal for now to avoid false positives in library usage.
    SecretPattern(
        "KV_PASSWORD_STRICT",
        re.compile(
            # Matched token = abcdef... but regex requires "password|access_key"
            # The test uses "token = ...". So DEFAULT_PATTERNS misses "token".
            # The KV_PASSWORD_PATTERN above has "token" but isn't in DEFAULT_PATTERNS list.
            # Let's add "token" to the strict pattern or include KV_PASSWORD_PATTERN.
            r"(?P<prefix>(?:password|access_key|token)\s*=\s*)(?P<secret>[^\s]+)",
            re.IGNORECASE,
        ),
    ),
]


class RedactingFilter(logging.Filter):
    """Logging filter that redacts sensitive information from log records."""

    def __init__(self, patterns: list[SecretPattern] | None = None):
        super().__init__()
        self.patterns = patterns or DEFAULT_PATTERNS

    def filter(self, record: logging.LogRecord) -> bool:
        """Modifies the record.msg and record.args in place if secrets are found."""
        # We redacts the string representation of the message.
        # This is a bit tricky because logging postpones formatting until emission.
        # Ideally, we format it here, redact, and then set args to empty to avoid double formatting?
        # Or we redact args separately?
        # Modifying record.msg is the standard way for filters.

        # If args exist, we should probably format the message first to ensure we catch secrets that span msg+args?
        # But Filter runs before formatter.
        # Standard practice: redaction usually happens on the final formatted string, but Filters work on Record.
        # Let's redact record.msg. If args are strings, redact them too.

        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)

        if record.args:
            new_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    new_args.append(self._redact(arg))
                else:
                    new_args.append(arg)
            record.args = tuple(new_args)

        return True

    def _redact(self, text: str) -> str:
        for p in self.patterns:
            # Check if pattern expects named groups for precise redaction
            if "prefix" in p.pattern.groupindex and "secret" in p.pattern.groupindex:
                # Use sub with function to replace only the secret group
                def replace_secret(match):
                    g_dict = match.groupdict()
                    prefix = g_dict.get("prefix", "")
                    suffix = g_dict.get("suffix", "")
                    secret_val = g_dict.get("secret", "")
                    # If secret is trivial/empty, skip?
                    return f"{prefix}{p.replacement}{suffix}"

                text = p.pattern.sub(replace_secret, text)
            else:
                # Simple replacement of the whole match
                text = p.pattern.sub(p.replacement, text)
        return text
