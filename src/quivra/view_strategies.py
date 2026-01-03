# src/quivra/view_strategies.py
"""
DEPRECATED: This module has been moved to quivra.views.strategies

Please update your imports:
    Old: from quivra.view_strategies import ViewStrategy, get_view_strategy_instance
    New: from quivra.views.strategies import ViewStrategy, get_view_strategy_instance
    Or:  from quivra.views import ViewStrategy, get_view_strategy_instance

This compatibility wrapper will be removed in a future version.
"""

import warnings

# Re-export everything from new location for backward compatibility
from .views.strategies import (  # noqa: F401
    ALL_VIEW_STRATEGIES,
    ColumnGlobalOptions,
    ColumnGlobalStrategy,
    GroupedColumnIterativeOptions,
    GroupedColumnIterativeStrategy,
    PredictorTargetCorrelationOptions,
    PredictorTargetCorrelationStrategy,
    SliceAggregateOptions,
    SliceAggregateStrategy,
    SliceColumnIterativeOptions,
    SliceColumnIterativeStrategy,
    ViewStrategy,
    get_view_strategy_instance,
)

# Issue deprecation warning
warnings.warn(
    "Importing from 'quivra.view_strategies' is deprecated. "
    "Use 'from quivra.views.strategies import ...' instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = [
    "ViewStrategy",
    "ALL_VIEW_STRATEGIES",
    "get_view_strategy_instance",
    "ColumnGlobalStrategy",
    "SliceColumnIterativeStrategy",
    "GroupedColumnIterativeStrategy",
    "SliceAggregateStrategy",
    "PredictorTargetCorrelationStrategy",
    "ColumnGlobalOptions",
    "SliceColumnIterativeOptions",
    "GroupedColumnIterativeOptions",
    "SliceAggregateOptions",
    "PredictorTargetCorrelationOptions",
]
