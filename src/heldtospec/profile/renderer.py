# src/heldtospec/profile/renderer.py
"""DEPRECATED: This module has moved to heldtospec.cli.profile_renderer.

This shim is maintained for backwards compatibility.
Please update your imports to use:
    from heldtospec.cli.profile_renderer import render_profile
"""

import warnings

warnings.warn(
    "heldtospec.profile.renderer is deprecated and will be removed in v1.0. "
    "Use heldtospec.cli.profile_renderer instead.",
    DeprecationWarning,
    stacklevel=2,
)

# Re-export for backwards compatibility
from heldtospec.cli.profile_renderer import _render_column, render_profile

__all__ = ["render_profile", "_render_column"]
