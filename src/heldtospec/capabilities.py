from enum import Enum, auto


class MetricInputMode(str, Enum):
    """Shape a metric consumes each time it is evaluated.

    Scope capabilities describe what a scope can produce.  Input mode answers
    the separate dispatch question: whether a metric consumes one selected
    column, the complete slice, or a predictor/target pair.  Keeping these
    concepts separate lets one window contain both per-column checks and a
    single aggregate check without duplicating the aggregate per column.
    """

    COLUMN = "column"
    SLICE = "slice"
    PREDICTOR_TARGET = "predictor_target"


class ScopeCapability(Enum):
    """
    Defines the features or characteristics of the data slice that a
    ScopeStrategy provides and that a Metric might require.
    """

    # --- Data Structure & Granularity ---
    ITERATES_OVER_COLUMNS = auto()  # Strategy yields data where metrics process one column at a time from the (potentially sliced/grouped) data.
    PROVIDES_AGGREGATE_SLICE = (
        auto()
    )  # Strategy yields a multi-column slice for metrics operating on the whole slice.
    PROVIDES_FULL_DATASOURCE = auto()  # Strategy yields the entire data source as a single slice (metrics might iterate columns or work on the whole).
    PROVIDES_PREDICTOR_TARGET_PAIR = (
        auto()
    )  # Strategy yields (X, y) for correlation/impact analysis.

    # --- Data Transformations ---
    ACCEPTS_DATASOURCE_GROUPING = (
        auto()
    )  # Strategy can process data grouped by specified columns.
    ACCEPTS_DATASOURCE_ORDERING = (
        auto()
    )  # Strategy can process data ordered by specified columns (often within groups).
    ACCEPTS_COLUMN_RANGE_SLICING = auto()  # Strategy uses a start_col,end_col mechanism to select a horizontal subset of columns.

    # --- Metric Input Expectations (more for documentation/future use, less for direct validation against strategy) ---
    # These describe what a metric *does* with the slice it receives.
    # METRIC_OPERATES_ON_SINGLE_COLUMN = auto() # Metric itself expects a single column (e.g. ColumnNullPercentage)
    # METRIC_OPERATES_ON_MULTI_COLUMN_SLICE = auto() # Metric itself expects a multi-column frame (e.g. RowCount on a slice)
    # METRIC_OPERATES_ON_XY_PAIR = auto() # Metric expects X, y data (e.g. PearsonR)

    def __str__(self) -> str:
        return self.name
