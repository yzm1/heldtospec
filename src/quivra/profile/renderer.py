# src/quivra/profile/renderer.py
"""DEPRECATED: This module has moved to quivra.cli.profile_renderer.

This shim is maintained for backwards compatibility.
Please update your imports to use:
    from quivra.cli.profile_renderer import render_profile
"""

import warnings

warnings.warn(
    "quivra.profile.renderer is deprecated and will be removed in v1.0. "
    "Use quivra.cli.profile_renderer instead.",
    DeprecationWarning,
    stacklevel=2,
)

# Re-export for backwards compatibility
from quivra.cli.profile_renderer import _render_column, render_profile

__all__ = ["render_profile", "_render_column"]
