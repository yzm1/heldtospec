from . import (
    junit,  # Register junit plugin
    plugins,  # Register built-in plugins
)
from .base import OutputTarget
from .registry import output_registry, register_output

__all__ = ["OutputTarget", "register_output", "output_registry"]
