# src/quivra/scopes/strategies/registry.py
from typing import Type

from ...errors import ConfigError
from .base import Scope

_SCOPE_REGISTRY: dict[str, type[Scope]] = {}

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


def register_scope(name: str):
    """Decorator to register a scope strategy."""

    def decorator(cls: type[Scope]):
        _SCOPE_REGISTRY[name] = cls
        cls.scope_name = name
        return cls

    return decorator


def get_scope(scope_name: str) -> Scope:
    """Retrieve a scope instance by name, handling aliases."""

    # Resolve alias if present
    resolved_name = _ALIASES.get(scope_name, scope_name)

    if resolved_name not in _SCOPE_REGISTRY:
        # Helper to suggest valid scopes
        valid = ", ".join(sorted(_SCOPE_REGISTRY.keys()))
        raise ConfigError(f"Unknown scope name: '{scope_name}'. Available: {valid}")

    scope_class = _SCOPE_REGISTRY[resolved_name]
    return scope_class()
