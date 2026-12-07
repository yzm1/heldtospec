from typing import Any

from pydantic import ValidationError as PydanticValidationError

from ...config import (
    AnalysisTask,
    ColumnMetricRule,
    MetricSpec,
    ParameterizedMetric,
    RootConfig,
)
from ...errors import ConfigError
from ...registry import get_all_metrics
from ..utils import prompts as questionary
from ..utils.inspection import _get_available_columns_for_estimator
from .metrics import prompt_metric_parameters, prompt_thresholds


def _prompt_name(config: RootConfig) -> str | None:
    """Prompt until the user supplies a unique estimator name or cancels."""
    while True:
        name = questionary.text("Enter estimator name:").ask()
        if name is None:
            return None
        if not any(task.name == name for task in config.analysis_tasks):
            return str(name)
        questionary.print(f"Estimator name '{name}' already exists.", style="fg:red")


def _available_columns(config: RootConfig, dataset_name: str) -> list[str]:
    columns = _get_available_columns_for_estimator(config, dataset_name)
    if columns:
        questionary.print(
            f"Heuristic columns for '{dataset_name}': {', '.join(columns)}",
            style="fg:cyan",
        )
    else:
        questionary.print(
            f"Warning: Could not determine columns for '{dataset_name}'. Enter manually.",
            style="fg:yellow",
        )
    return columns


def _select_or_enter_column(
    message: str, choices: list[str], manual_message: str
) -> str | None:
    """Select an inferred column, falling back to a manual name."""
    manual = "(Not Applicable / Select Manually)"
    selected = questionary.select(message, choices=[manual, *choices]).ask()
    if selected is None:
        return None
    if selected == manual:
        selected = questionary.text(manual_message).ask()
    return None if selected is None else str(selected)


def _prompt_view_options(
    available_columns: list[str],
) -> tuple[str, dict[str, Any]] | None:
    choice = questionary.select(
        "Select view type:",
        choices=[
            "columns (Global Column Scope)",
            "grouped (Grouped Iterative Scope)",
            "aggregate (Slice Aggregate Scope)",
            "predictor_target_correlation (Impact Scope)",
        ],
        default="columns (Global Column Scope)",
    ).ask()
    if choice is None:
        return None
    view = str(choice).split(" ", 1)[0]
    if view not in {"columns", "grouped", "aggregate", "predictor_target_correlation"}:
        view = "columns"

    options: dict[str, Any] = {}
    if view == "grouped":
        id_column = _select_or_enter_column(
            "Select ID column:", available_columns, "Enter ID column name manually:"
        )
        if id_column is None:
            return None
        order_column = _select_or_enter_column(
            "Select order column:",
            available_columns,
            "Enter order column name manually:",
        )
        if order_column is None:
            return None
        options.update(id_col=id_column, order_col=order_column)
    elif view == "aggregate":
        column_range = questionary.text(
            "Enter column range (e.g., col_start,col_end):"
        ).ask()
        if column_range is None:
            return None
        options["column_range"] = column_range
    elif view == "predictor_target_correlation":
        grouped = questionary.checkbox(
            "Select columns to group by (optional):", choices=available_columns
        ).ask()
        if grouped is None:
            return None
        predictors = questionary.checkbox(
            "Select predictor columns:", choices=available_columns
        ).ask()
        if predictors is None:
            return None
        targets = questionary.checkbox(
            "Select target columns:",
            choices=[
                column for column in available_columns if column not in predictors
            ],
        ).ask()
        if targets is None:
            return None
        options.update(
            group_by_cols=grouped,
            predictor_cols=predictors,
            target_cols=targets,
        )
    return view, options


def _parameterize_metrics(names: list[str]) -> list[MetricSpec]:
    metrics: list[MetricSpec] = []
    for name in names:
        parameters = prompt_metric_parameters(name)
        metrics.append(
            ParameterizedMetric(name=name, parameters=parameters)
            if parameters
            else name
        )
    return metrics


def _prompt_column_rules(metric_names: list[str]) -> list[ColumnMetricRule] | None:
    define_rules = questionary.confirm(
        "Define column-specific metric rules?", default=False
    ).ask()
    if define_rules is None:
        return None
    rules: list[ColumnMetricRule] = []
    while define_rules:
        raw_columns = questionary.text(
            "Enter column name/pattern/regex (or comma-separated list, or 'done'):"
        ).ask()
        if raw_columns is None or str(raw_columns).lower() == "done":
            break
        columns = [part.strip() for part in str(raw_columns).split(",")]
        selected = questionary.checkbox(
            f"Select metrics for columns matching '{raw_columns}':",
            choices=metric_names,
        ).ask()
        if selected is None:
            break
        if not selected:
            questionary.print(
                "No metrics selected for this rule. Skipping.", style="fg:yellow"
            )
            continue
        try:
            rules.append(
                ColumnMetricRule(
                    cols=columns,
                    metrics=_parameterize_metrics(selected),
                )
            )
        except PydanticValidationError as exc:
            questionary.print(f"Error in column rule definition: {exc}", style="fg:red")
    return rules


def _prompt_metrics() -> tuple[list[MetricSpec], list[ColumnMetricRule]] | None:
    metric_names = list(get_all_metrics())
    if not metric_names:
        questionary.print(
            "Warning: No metrics registered. Estimator will have no metrics.",
            style="fg:yellow",
        )
        return [], []
    selected = questionary.checkbox(
        "Select default metrics (applied if no column rule matches):",
        choices=metric_names,
    ).ask()
    if selected is None:
        return None
    defaults = _parameterize_metrics(selected)
    rules = _prompt_column_rules(metric_names)
    return None if rules is None else (defaults, rules)


def prompt_estimator(config: RootConfig) -> AnalysisTask | None:
    """Interactively prompt for one analysis task."""
    if not config.data_sources:
        questionary.print(
            "No datasets defined. Please add a dataset first.", style="fg:red"
        )
        return None
    name = _prompt_name(config)
    if name is None:
        return None
    dataset_name = questionary.select(
        "Select dataset for this estimator:",
        choices=[source.name for source in config.data_sources],
    ).ask()
    if dataset_name is None:
        return None
    view = _prompt_view_options(_available_columns(config, str(dataset_name)))
    if view is None:
        return None
    metrics = _prompt_metrics()
    if metrics is None:
        return None
    default_metrics, column_rules = metrics
    used_metrics = [*default_metrics]
    for rule in column_rules:
        used_metrics.extend(rule.metrics)
    thresholds = prompt_thresholds(used_metrics)
    try:
        return AnalysisTask(
            name=name,
            data_source_name=str(dataset_name),
            scope=view[0],
            scope_options=view[1],
            default_metrics=default_metrics,
            column_metrics=column_rules,
            thresholds=thresholds,
        )
    except (PydanticValidationError, ConfigError) as exc:
        questionary.print(
            f"Error creating estimator configuration: {exc}", style="fg:red"
        )
        return None
