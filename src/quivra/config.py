# src/quivra/config.py

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from .errors import ConfigError
from .log import logger


class FileSpec(BaseModel):
    """Specification for loading a single file."""

    alias: str
    path: str
    cols: list[str] | Literal["All", "None"] = "All"
    rename: dict[str, str] = Field(default_factory=dict)
    row_query: str | None = None
    data_path: str | None = None
    json_columns_to_normalize: list[str] | None = None


class JoinRule(BaseModel):
    """Defines a join operation between two file aliases within a Dataset."""

    left: str
    right: str
    how: Literal["inner", "left", "right", "outer", "cross", "semi", "anti"] = "inner"


class Dataset(BaseModel):
    """Represents a logical dataset built from one or more files and joins."""

    name: str
    files: list[FileSpec]
    join: list[JoinRule] = Field(default_factory=list)


class ColumnMetricRule(BaseModel):
    """Rule to apply specific metrics to matching columns."""

    cols: list[str]
    metrics: list[str]


class Estimator(BaseModel):
    """Defines an analysis task: applies metrics to a dataset using a specific view."""

    name: str
    dataset: str
    view: Literal["vertical-iter", "vertical-multi", "horizontal", "impact"]

    id_col: str | None = None
    order_col: str | None = None
    column_range: str | None = None

    group_by: list[str] = Field(default_factory=list)
    predictors: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)

    default_metrics: list[str] = Field(default_factory=list)
    column_metrics: list[ColumnMetricRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_view_specific_fields(self):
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
            raise ConfigError(
                f"Estimator '{self.name}' (view: '{view_type}'): {'; '.join(error_messages)}"
            )
        return self


class RootConfig(BaseModel):
    """The root configuration object loaded from the YAML file."""

    datasets: list[Dataset] = Field(default_factory=list)
    estimators: list[Estimator] = Field(default_factory=list)

    # Optional: New field to specify additional metric packages to load
    metric_packages: list[str] | None = Field(
        default_factory=list,
        description="List of additional Python package names to scan for metrics (e.g., ['my_custom_metrics.financial', 'another_plugin.experimental']).",
    )

    @staticmethod
    def merge(*configs: "RootConfig") -> "RootConfig":
        """
        Deep-merges several RootConfig objects. Last config wins on dataset name conflicts.
        Estimators and metric_packages are concatenated, with duplicates in metric_packages removed.
        """
        merged_datasets: dict[str, Dataset] = {}
        merged_estimators: list[Estimator] = []

        # Use a set for metric_packages to handle uniqueness easily, then convert to list
        temp_metric_packages: set[str] = set()

        for cfg_idx, cfg in enumerate(configs):
            if cfg is None:
                continue

            # Merge datasets
            for ds in cfg.datasets or []:  # handle if cfg.datasets is None
                if ds.name in merged_datasets:
                    logger.debug(
                        f"Merging configs: Dataset '{ds.name}' from source {cfg_idx + 1} overrides previous."
                    )
                merged_datasets[ds.name] = ds

            # Concatenate estimators
            if cfg.estimators:  # handle if cfg.estimators is None
                merged_estimators.extend(cfg.estimators)

            # Concatenate metric_packages, ensuring uniqueness
            if cfg.metric_packages:  # handle if cfg.metric_packages is None
                for pkg_name in cfg.metric_packages:
                    if (
                        isinstance(pkg_name, str) and pkg_name
                    ):  # ensure it's a non-empty string
                        temp_metric_packages.add(pkg_name)

        return RootConfig(
            datasets=list(merged_datasets.values()),
            estimators=merged_estimators,
            metric_packages=sorted(
                list(temp_metric_packages)
            ),  # Convert set to sorted list
        )
