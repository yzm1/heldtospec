# src/lydite/diff/renderer.py
"""DEPRECATED: This module has moved to lydite.cli.diff_renderer.

This shim is maintained for backwards compatibility.
Please update your imports to use:
    from lydite.cli.diff_renderer import render_diff
"""

import warnings

warnings.warn(
    "lydite.diff.renderer is deprecated and will be removed in v1.0. "
    "Use lydite.cli.diff_renderer instead.",
    DeprecationWarning,
    stacklevel=2,
)

# Re-export for backwards compatibility
from lydite.cli.diff_renderer import render_diff

__all__ = ["render_diff"]
