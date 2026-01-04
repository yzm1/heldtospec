# src/quivra/views/__init__.py
"""Views package for Quivra - strategy-based data slicing and iteration."""

# Import helper functions from view_helpers module
from .helpers import (
    _range,
    horizontal,
    horizontal_slice_aggregate,
    impact,
    vertical_iter,
    vertical_multi,
)

# Import and re-export from strategies for convenient access
from .strategies import (
    ALL_VIEW_STRATEGIES,
    # Option models
    ColumnGlobalOptions,
    # Strategy classes
    ColumnGlobalStrategy,
    EachRowOptions,
    EachRowStrategy,
    GroupedColumnIterativeOptions,
    GroupedColumnIterativeStrategy,
    PartitionedOptions,
    PartitionedStrategy,
    SampledOptions,
    SampledStrategy,
    PredictorTargetCorrelationOptions,
    PredictorTargetCorrelationStrategy,
    SliceAggregateOptions,
    SliceAggregateStrategy,
    SliceColumnIterativeOptions,
    SliceColumnIterativeStrategy,
    ViewStrategy,
    get_view_strategy_instance,
)

__all__ = [
    # Core strategy exports
    "ViewStrategy",
    "ALL_VIEW_STRATEGIES",
    "STRATEGY_ALIASES",
    "get_view_strategy_instance",
    # Strategy classes
    "ColumnGlobalStrategy",
    "SliceColumnIterativeStrategy",
    "GroupedColumnIterativeStrategy",
    "SliceAggregateStrategy",
    "PredictorTargetCorrelationStrategy",
    # Option models
    "ColumnGlobalOptions",
    "SliceColumnIterativeOptions",
    "GroupedColumnIterativeOptions",
    "SliceAggregateOptions",
    "PredictorTargetCorrelationOptions",
    # Helper functions from view_helpers.py
    "_range",
    "vertical_iter",
    "vertical_multi",
    "horizontal",
    "horizontal_slice_aggregate",
    "impact",
]
