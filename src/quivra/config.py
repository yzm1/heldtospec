# --- src/quivra/config.py ---

from typing import Dict
from typing import List
from typing import Literal
from typing import Optional

from pydantic import BaseModel
from pydantic import Field
from pydantic import model_validator

from .errors import ConfigError
from .log import logger  # Import logger for use in merge method


class FileSpec(BaseModel):
    """Specification for loading a single file."""

    alias: str  # Short alias used in joins and potentially logs
    path: str  # Path to the data file (relative or absolute)
    cols: List[str] | Literal["All", "None"] = (
        "All"  # Columns to select ('All', 'None', or list)
    )
    rename: Dict[str, str] = Field(
        default_factory=dict
    )  # Mapping of {old_name: new_name}
    row_query: Optional[str] = None  # Polars SQL expression string for row filtering
    data_path: Optional[str] = (
        None  # For JSON: dot-separated path to nested data (e.g., "results.data")
    )
    json_columns_to_normalize: Optional[List[str]] = (
        None  # For flat files: list of columns containing JSON strings to expand
    )


class JoinRule(BaseModel):
    """Defines a join operation between two file aliases within a Dataset."""

    left: str  # Join key in the left frame, format: "alias.column"
    right: str  # Join key in the right frame, format: "alias.column"
    how: Literal[  # Type of join
        "inner", "left", "right", "outer", "cross", "semi", "anti"
    ] = "inner"


class Dataset(BaseModel):
    """Represents a logical dataset built from one or more files and joins."""

    name: str  # Unique name for this dataset
    files: List[FileSpec]  # List of files to load for this dataset
    join: List[JoinRule] = Field(
        default_factory=list
    )  # List of join rules to apply sequentially


class ColumnMetricRule(BaseModel):
    """Rule to apply specific metrics to matching columns."""

    cols: List[
        str
    ]  # List of exact column names or regex patterns (e.g., ["id", "^value_.*$"])
    metrics: List[str]  # List of metric names to apply if a column matches


class Estimator(BaseModel):
    """Defines an analysis task: applies metrics to a dataset using a specific view."""

    name: str  # Unique name for this estimator/analysis task
    dataset: str  # Name of the Dataset (defined above) to use as input
    view: Literal[
        "vertical-iter", "vertical-multi", "horizontal", "impact"
    ]  # How to slice/view the data

    # View-specific arguments
    id_col: Optional[str] = None  # Required for vertical-iter view
    order_col: Optional[str] = None  # Required for vertical-iter view
    column_range: Optional[str] = (
        None  # Required for horizontal view (e.g., "col_start,col_end")
    )

    # Impact view arguments
    group_by: List[str] = Field(
        default_factory=list
    )  # Columns to group by before impact analysis
    predictors: List[str] = Field(default_factory=list)  # Predictor column names
    targets: List[str] = Field(default_factory=list)  # Target column names

    # Metric application rules
    default_metrics: List[str] = Field(
        default_factory=list
    )  # Metrics applied by default (to all cols or impact view)
    column_metrics: List[ColumnMetricRule] = Field(
        default_factory=list
    )  # Specific rules for columns

    @model_validator(mode="after")
    def _check_view_specific_fields(self):
        """Validate that required arguments are provided for the selected view."""
        error_messages = []
        view_type = self.view
        if view_type == "vertical-iter":
            if not self.id_col:
                error_messages.append("id_col is required")
            if not self.order_col:
                error_messages.append("order_col is required")
        elif view_type == "horizontal":
            if not self.column_range:
                error_messages.append("column_range is required")
        elif view_type == "impact":
            if not self.predictors:
                error_messages.append("predictors list cannot be empty")
            if not self.targets:
                error_messages.append("targets list cannot be empty")

        if error_messages:
            # Raise Quivra's ConfigError for consistency
            raise ConfigError(
                f"Estimator '{self.name}' (view: '{view_type}'): {'; '.join(error_messages)}"
            )
        return self


class RootConfig(BaseModel):
    """The root configuration object loaded from the YAML file."""

    datasets: List[Dataset] = Field(default_factory=list)
    estimators: List[Estimator] = Field(default_factory=list)

    @staticmethod
    def merge(*configs: "RootConfig") -> "RootConfig":
        """
        Deep-merges several RootConfig objects. Last config wins on dataset name conflicts.
        Estimators are concatenated.
        """
        merged_datasets: Dict[str, Dataset] = {}
        merged_estimators: List[Estimator] = []
        for cfg_idx, cfg in enumerate(configs):
            if cfg is None:
                continue
            for ds in cfg.datasets:
                if ds.name in merged_datasets:
                    logger.debug(
                        f"Merging configs: Dataset '{ds.name}' from source {cfg_idx + 1} overrides previous."
                    )
                merged_datasets[ds.name] = ds
            merged_estimators.extend(cfg.estimators)
        # Create a new RootConfig instance with the merged data
        return RootConfig(
            datasets=list(merged_datasets.values()), estimators=merged_estimators
        )
