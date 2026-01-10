# src/quivra/scopes/__init__.py
"""Scopes package for Quivra - defining how analysis tasks are scoped/sliced."""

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
    PartitionedScope,
    PartitionedScopeOptions,
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
    SampledScope,
    SampledScopeOptions,
    # Scope classes
    Scope,
    SliceAggregateScope,
    SliceAggregateScopeOptions,
    SliceColumnIterativeScope,
    SliceColumnIterativeScopeOptions,
    WindowedScope,
    WindowedScopeOptions,
    get_scope,
    register_scope,
)

__all__ = [
    # Core scope exports
    "Scope",
    "ALL_SCOPES",
    "get_scope",
    # Scope classes
    "ColumnGlobalScope",
    "EachRowScope",
    "GroupedColumnIterativeScope",
    "PartitionedScope",
    "PredictorTargetCorrelationScope",
    "SampledScope",
    "SliceAggregateScope",
    "SliceColumnIterativeScope",
    "WindowedScope",
    # Option models
    "ColumnGlobalScopeOptions",
    "EachRowScopeOptions",
    "GroupedColumnIterativeScopeOptions",
    "PartitionedScopeOptions",
    "PredictorTargetCorrelationScopeOptions",
    "SampledScopeOptions",
    "SliceAggregateScopeOptions",
    "SliceColumnIterativeScopeOptions",
    "WindowedScopeOptions",
]
