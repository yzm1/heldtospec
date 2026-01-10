from . import (
    junit,  # Register junit plugin
    plugins,  # Register built-in plugins
    slack,  # Register Slack webhook plugin
)
from .base import OutputTarget
from .registry import output_registry, register_output

__all__ = ["OutputTarget", "register_output", "output_registry"]
