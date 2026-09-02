from .base import Scope
from .correlation import (
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
)
from .global_scope import ColumnGlobalScope, ColumnGlobalScopeOptions
from .grouped import GroupedColumnIterativeScope, GroupedColumnIterativeScopeOptions
from .partitioned import PartitionedScope, PartitionedScopeOptions
from .registry import (
    _ALIASES,
    _SCOPE_REGISTRY,
    get_scope,
    load_scope_plugins,
    register_scope,
)
from .row_scope import EachRowScope, EachRowScopeOptions
from .sampled import SampledScope, SampledScopeOptions
from .slice import (
    BaseRangeSliceScope,
    SliceAggregateScope,
    SliceAggregateScopeOptions,
    SliceColumnIterativeScope,
    SliceColumnIterativeScopeOptions,
)
from .windowed import WindowedScope, WindowedScopeOptions

# Register aliases
for alias, target in _ALIASES.items():
    if target in _SCOPE_REGISTRY and alias not in _SCOPE_REGISTRY:
        _SCOPE_REGISTRY[alias] = _SCOPE_REGISTRY[target]

ALL_SCOPES = _SCOPE_REGISTRY

__all__ = [
    "Scope",
    "get_scope",
    "register_scope",
    "load_scope_plugins",
    "ALL_SCOPES",
    "ColumnGlobalScope",
    "ColumnGlobalScopeOptions",
    "EachRowScope",
    "EachRowScopeOptions",
    "GroupedColumnIterativeScope",
    "GroupedColumnIterativeScopeOptions",
    "PartitionedScope",
    "PartitionedScopeOptions",
    "SampledScope",
    "SampledScopeOptions",
    "WindowedScope",
    "WindowedScopeOptions",
    "BaseRangeSliceScope",
    "SliceAggregateScope",
    "SliceAggregateScopeOptions",
    "SliceColumnIterativeScope",
    "SliceColumnIterativeScopeOptions",
    "PredictorTargetCorrelationScope",
    "PredictorTargetCorrelationScopeOptions",
]
