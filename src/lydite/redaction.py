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
#: `webhook_url` and `connection_string` are here because the *whole value* is
#: the credential: a Slack or Teams incoming-webhook URL grants posting rights
#: to whoever holds it, and the secret lives in the URL path rather than in a
#: `user:pass@host` prefix, so `URI_PASSWORD_PATTERN` never matched it. The
#: output plugins each carry a `_mask_webhook_url` for their own logging, but
#: anything dumping a config generically - `--show-resolved` - reached neither.
# These are the *names* of keys to redact, not a password. Bandit parses
# everything after `nosec` as test ids, so the reason lives here.
_KV_SECRET_KEYS = r"password|passwd|pwd|secret|token|api_key|apikey|access_key|accountkey|sharedaccesskey|webhook_url|webhook|connection_string"  # nosec B105

KV_SECRET_PATTERN = re.compile(
    rf"(?P<prefix>(?:{_KV_SECRET_KEYS})\s*[=:]\s*)(?P<secret>[^\s,;'\"]+)",
    re.IGNORECASE,
)

DEFAULT_PATTERNS = [
    SecretPattern("URI_PASSWORD", URI_PASSWORD_PATTERN),
    SecretPattern("KV_SECRET", KV_SECRET_PATTERN),
]


def redact_text(text: str, patterns: list[SecretPattern] | None = None) -> str:
    """Redact known secret forms in arbitrary user-visible text.

    The text around each secret is preserved deliberately, so a redacted log
    line still says what was removed::

        >>> redact_text("connecting with password=hunter2")
        'connecting with password=[REDACTED]'
        >>> redact_text("postgresql://user:hunter2@host:5432/db")
        'postgresql://user:[REDACTED]@host:5432/db'

    Args:
        text: The text to redact.
        patterns: Patterns to apply, replacing the defaults rather than adding
            to them. A pattern naming both a ``prefix`` and a ``secret`` group
            keeps the prefix (and an optional ``suffix``) and replaces only the
            secret; any other pattern has its whole match replaced.

    Returns:
        The text with every match replaced by its pattern's replacement.
    """
    for secret_pattern in patterns or DEFAULT_PATTERNS:
        pattern = secret_pattern.pattern
        if "prefix" in pattern.groupindex and "secret" in pattern.groupindex:

            def replace_secret(
                match: re.Match[str], replacement: str = secret_pattern.replacement
            ) -> str:
                groups = match.groupdict()
                # `or ''` rather than a `.get` default: a group that is present
                # but did not participate in the match -- an optional
                # `(?P<prefix>tag:)?` against text without the tag -- yields
                # None, not a missing key, so the default never fires and the
                # literal string "None" was rendered into the redacted output
                # ("bare None[REDACTED] here"). Mutation testing surfaced this:
                # three mutants changing the `prefix` default all survived,
                # because that default is unreachable, while the equivalent
                # mutants on `suffix` were killed -- KV_SECRET_PATTERN has no
                # suffix group, so only that one was ever load-bearing.
                prefix = groups.get("prefix") or ""
                suffix = groups.get("suffix") or ""
                return f"{prefix}{replacement}{suffix}"

            text = pattern.sub(replace_secret, text)
        else:
            text = pattern.sub(secret_pattern.replacement, text)
    return text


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
        return redact_text(text, self.patterns)
