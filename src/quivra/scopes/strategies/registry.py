# src/quivra/scopes/strategies/registry.py
import logging
import sys
from typing import Callable, Type

from ...errors import ConfigError
from .base import Scope

if sys.version_info >= (3, 10):
    from importlib import metadata
else:
    import importlib_metadata as metadata  # type: ignore

logger = logging.getLogger(__name__)

_SCOPE_REGISTRY: dict[str, type[Scope]] = {}
_PLUGINS_LOADED = False
ENTRY_POINT_GROUP = "quivra.scopes"

# Add aliases for backward compatibility
_ALIASES = {
    # New internal names -> User facing names
    "column_global": "each_column",
    "grouped_column_iterative": "per_group",
    "slice_aggregate": "table",
    "slice_column_iterative": "column_range",
    "predictor_target_correlation": "correlation",
    # Legacy aliases (from v1)
    "columns": "each_column",
    "grouped": "per_group",
    "aggregate": "table",
}


def register_scope(name: str) -> Callable[[type[Scope]], type[Scope]]:
    """Decorator to register a scope strategy."""

    def decorator(cls: type[Scope]) -> type[Scope]:
        _SCOPE_REGISTRY[name] = cls
        cls.scope_name = name
        return cls

    return decorator


def _load_plugins() -> None:
    """Load plugins from the entry point group."""
    global _PLUGINS_LOADED
    if _PLUGINS_LOADED:
        return

    # Use select() for Python 3.10+ compatibility or standard fallback
    try:
        eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
    except TypeError:
        # Fallback for older importlib_metadata or Python < 3.10
        all_eps = metadata.entry_points()
        if hasattr(all_eps, "select"):
            eps = all_eps.select(group=ENTRY_POINT_GROUP)
        else:
            # Python 3.8/3.9 stdlib behavior
            eps = all_eps.get(ENTRY_POINT_GROUP, [])

    for ep in eps:
        try:
            plugin_cls = ep.load()
            if not issubclass(plugin_cls, Scope):
                logger.warning(
                    f"Plugin '{ep.name}' is not a subclass of Scope. Skipping."
                )
                continue

            # Use the entry point name as the registry key
            name = ep.name
            if name in _SCOPE_REGISTRY:
                logger.debug(f"Overwriting built-in scope '{name}' with plugin.")

            _SCOPE_REGISTRY[name] = plugin_cls
            # Also set the internal scope_name if not set (or if different)
            if not hasattr(plugin_cls, "scope_name"):
                plugin_cls.scope_name = name

            logger.info(f"Registered scope plugin: '{name}'")
        except Exception as e:
            logger.warning(f"Failed to load scope plugin '{ep.name}': {e}")

    _PLUGINS_LOADED = True


def get_scope(scope_name: str) -> Scope:
    """Retrieve a scope instance by name, handling aliases."""

    # Ensure plugins are loaded
    _load_plugins()

    # Resolve alias if present
    resolved_name = _ALIASES.get(scope_name, scope_name)

    if resolved_name not in _SCOPE_REGISTRY:
        # Helper to suggest valid scopes
        valid = ", ".join(sorted(_SCOPE_REGISTRY.keys()))
        raise ConfigError(f"Unknown scope name: '{scope_name}'. Available: {valid}")

    scope_class = _SCOPE_REGISTRY[resolved_name]
    return scope_class()
