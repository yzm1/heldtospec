# src/heldtospec/scopes/strategies/registry.py
import logging
from typing import Callable

from ...errors import ConfigError, PluginLoadError, PluginRegistrationError
from ...plugin_contract import DuplicatePolicy, discover_entry_points
from .base import Scope

logger = logging.getLogger(__name__)

_SCOPE_REGISTRY: dict[str, type[Scope]] = {}
_PLUGINS_LOADED = False
ENTRY_POINT_GROUP = "heldtospec.scopes"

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


def register_scope(
    name: str, *, override: bool = False
) -> Callable[[type[Scope]], type[Scope]]:
    """Decorator to register a scope strategy."""

    def decorator(cls: type[Scope]) -> type[Scope]:
        existing = _SCOPE_REGISTRY.get(name)
        if existing is not None and existing is not cls:
            if not override:
                raise PluginRegistrationError(
                    f"Scope '{name}' is already registered by "
                    f"{existing.__module__}.{existing.__qualname__}; pass "
                    "override=True to replace it explicitly",
                    plugin_name=name,
                    entry_point=ENTRY_POINT_GROUP,
                )
            logger.warning("Explicitly replacing scope '%s'", name)
        _SCOPE_REGISTRY[name] = cls
        cls.scope_name = name
        return cls

    return decorator


def _load_plugins(
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
) -> None:
    """Load plugins from the entry point group."""
    global _PLUGINS_LOADED
    if _PLUGINS_LOADED:
        return

    for plugin in discover_entry_points(
        ENTRY_POINT_GROUP, duplicate_policy=duplicate_policy
    ):
        plugin_cls = plugin.load()
        if not isinstance(plugin_cls, type) or not issubclass(plugin_cls, Scope):
            raise PluginLoadError(
                f"Scope plugin '{plugin.name}' from {plugin.identity} must be a "
                "Scope subclass",
                plugin_name=plugin.name,
                entry_point=f"{plugin.group}:{plugin.value}",
            )
        register_scope(
            plugin.name,
            override=duplicate_policy == DuplicatePolicy.REPLACE,
        )(plugin_cls)
        logger.info(
            "Registered scope plugin '%s' from %s", plugin.name, plugin.identity
        )

    _PLUGINS_LOADED = True


def load_scope_plugins(
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
) -> None:
    """Discover installed scopes, optionally selecting explicit replacement."""
    _load_plugins(duplicate_policy)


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
