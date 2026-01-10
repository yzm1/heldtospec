from .base import Scope
from .correlation import (
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
)
from .global_scope import (
    ColumnGlobalScope,
    ColumnGlobalScopeOptions,
)
from .grouped import (
    GroupedColumnIterativeScope,
    GroupedColumnIterativeScopeOptions,
)
from .registry import get_scope, register_scope
from .row_scope import (
    EachRowScope,
    EachRowScopeOptions,
)
from .slice import (
    SliceAggregateScope,
    SliceAggregateScopeOptions,
    SliceColumnIterativeScope,
    SliceColumnIterativeScopeOptions,
)

ALL_SCOPES = [
    ColumnGlobalScope,
    EachRowScope,
    GroupedColumnIterativeScope,
    PredictorTargetCorrelationScope,
    SliceAggregateScope,
    SliceColumnIterativeScope,
]
