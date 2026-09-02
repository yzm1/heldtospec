# src/heldtospec/diff/renderer.py
"""DEPRECATED: This module has moved to heldtospec.cli.diff_renderer.

This shim is maintained for backwards compatibility.
Please update your imports to use:
    from heldtospec.cli.diff_renderer import render_diff
"""

import warnings

warnings.warn(
    "heldtospec.diff.renderer is deprecated and will be removed in v1.0. "
    "Use heldtospec.cli.diff_renderer instead.",
    DeprecationWarning,
    stacklevel=2,
)

# Re-export for backwards compatibility
from heldtospec.cli.diff_renderer import render_diff

__all__ = ["render_diff"]
