# src/heldtospec/scopes/__init__.py
"""Scopes package for HeldToSpec - defining how analysis tasks are scoped/sliced."""

# Import and re-export from definitions
from .strategies import (
    ALL_SCOPES,
    ColumnGlobalScope,
    # Option models
    ColumnGlobalScopeOptions,
    EachRowScope,
    EachRowScopeOptions,
    GroupedColumnIterativeScope,
    GroupedColumnIterativeScopeOptions,
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
    # Scope classes
    Scope,
    SliceAggregateScope,
    SliceAggregateScopeOptions,
    SliceColumnIterativeScope,
    SliceColumnIterativeScopeOptions,
    get_scope,
    load_scope_plugins,
    register_scope,
)

__all__ = [
    # Core scope exports
    "Scope",
    "ALL_SCOPES",
    "get_scope",
    "load_scope_plugins",
    "register_scope",
    # Scope classes
    "ColumnGlobalScope",
    "EachRowScope",
    "GroupedColumnIterativeScope",
    "PredictorTargetCorrelationScope",
    "SliceAggregateScope",
    "SliceColumnIterativeScope",
    # Option models
    "ColumnGlobalScopeOptions",
    "EachRowScopeOptions",
    "GroupedColumnIterativeScopeOptions",
    "PredictorTargetCorrelationScopeOptions",
    "SliceAggregateScopeOptions",
    "SliceColumnIterativeScopeOptions",
]
