"""Back-compatibility shim for the pre-split ``validity_checks`` module.

This file was 807 lines of metrics until they were split into the
``validity/`` package; every name below now lives in a submodule there and
is re-exported here so the old import path keeps working. No other module
in ``src/`` imports it, but it is not dead weight: ``docs/api/metrics.md``
renders the "Validity Checks" section from *this* module, so mkdocstrings
follows these re-exports to reach the real docstrings. Six test modules
also still use the old path.

It is *not* what registers these metrics: ``metric_loader`` discovers them
by walking ``validity/`` with ``pkgutil``, so importing this module twice,
or not at all, leaves the registry identical.

No deprecation warning is emitted because the API docs and supported imports
still use this compatibility path.
"""

from .validity import (
    AllowedValues,
    ForbiddenValues,
    FutureDateCheck,
    LeadingTrailingWhitespace,
    StringLengthRange,
    ValueRange,
    date_format_consistency,
    enum_check,
    expr_check,
    monotonic_check,
    numeric_precision,
    range_check,
    regex_match,
    type_mismatch_check,
    unique_key_check,
)

# Re-export for compatibility
__all__ = [
    "regex_match",
    "range_check",
    "enum_check",
    "unique_key_check",
    "type_mismatch_check",
    "ValueRange",
    "AllowedValues",
    "ForbiddenValues",
    "StringLengthRange",
    "LeadingTrailingWhitespace",
    "numeric_precision",
    "FutureDateCheck",
    "monotonic_check",
    "date_format_consistency",
    "expr_check",
]
