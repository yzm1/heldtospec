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

#: Key names redacted by the default filter. `access_key` also covers
#: `aws_secret_access_key` by substring. `api_key`/`apikey`/`secret` were
#: defined in KV_PASSWORD_PATTERN above but never reached DEFAULT_PATTERNS, so
#: a user who explicitly asked for redaction still had them logged in clear.
_KV_SECRET_KEYS = r"password|passwd|pwd|secret|token|api_key|apikey|access_key|accountkey|sharedaccesskey"

KV_SECRET_PATTERN = re.compile(
    rf"(?P<prefix>(?:{_KV_SECRET_KEYS})\s*[=:]\s*)(?P<secret>[^\s,;'\"]+)",
    re.IGNORECASE,
)

DEFAULT_PATTERNS = [
    SecretPattern("URI_PASSWORD", URI_PASSWORD_PATTERN),
    SecretPattern("KV_SECRET", KV_SECRET_PATTERN),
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

        # Format first, then redact, then clear args.
        #
        # Redacting record.msg while args are still pending is unsafe: a call
        # like logger.info("password=%s", secret) has the *placeholder* inside
        # the pattern's match, so `%s` itself was replaced by [REDACTED]. The
        # message then had no placeholder left and emission failed with
        # "TypeError: not all arguments converted during string formatting" -
        # enabling redaction broke the log call instead of cleaning it.
        #
        # Formatting up front also catches secrets that only appear once msg
        # and args are combined, which inspecting them separately cannot.
        if record.args:
            try:
                record.msg = self._redact(record.getMessage())
            except Exception:
                # Malformed format string - redact the parts we can rather
                # than letting the filter raise and drop the record.
                if isinstance(record.msg, str):
                    record.msg = self._redact(record.msg)
                return True
            record.args = ()
        elif isinstance(record.msg, str):
            record.msg = self._redact(record.msg)

        return True

    def _redact(self, text: str) -> str:
        for p in self.patterns:
            # Check if pattern expects named groups for precise redaction
            if "prefix" in p.pattern.groupindex and "secret" in p.pattern.groupindex:
                # Use sub with function to replace only the secret group
                def replace_secret(
                    match: re.Match[str], replacement: str = p.replacement
                ) -> str:
                    g_dict = match.groupdict()
                    prefix = g_dict.get("prefix", "")
                    suffix = g_dict.get("suffix", "")

                    # If secret is trivial/empty, skip?
                    return f"{prefix}{replacement}{suffix}"

                text = p.pattern.sub(replace_secret, text)
            else:
                # Simple replacement of the whole match
                text = p.pattern.sub(p.replacement, text)
        return text
