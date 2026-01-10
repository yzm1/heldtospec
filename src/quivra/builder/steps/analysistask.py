from typing import Any

import questionary  # type: ignore
from pydantic import ValidationError as PydanticValidationError

from ...config import AnalysisTask, ColumnMetricRule, RootConfig
from ...errors import ConfigError
from ...registry import get_all_metrics
from ..utils.inspection import _get_available_columns_for_estimator
from .metrics import prompt_metric_parameters, prompt_thresholds


def prompt_estimator(config: RootConfig) -> AnalysisTask | None:
    """Interactively prompts for AnalysisTask details."""
    if not config.data_sources:
        print_result = questionary.print(
            "No datasets defined. Please add a dataset first.", style="fg:red"
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
        return None

    text_prompt = questionary.text("Enter estimator name:")
    name = text_prompt.ask()
    if name is None:
        return None
    if any(e.name == name for e in config.analysis_tasks):
        print_result = questionary.print(
            f"Estimator name '{name}' already exists.", style="fg:red"
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
        return prompt_estimator(config)

    select_prompt = questionary.select(
        "Select dataset for this estimator:",
        choices=[ds.name for ds in config.data_sources],
    )
    dataset_name = select_prompt.ask()
    if dataset_name is None:
        return None

    available_cols = _get_available_columns_for_estimator(config, dataset_name)
    col_choices_with_na = ["(Not Applicable / Select Manually)"] + available_cols
    if available_cols:
        print_result = questionary.print(
            f"Heuristic columns for '{dataset_name}': {', '.join(available_cols)}",
            style="fg:cyan",
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
    else:
        print_result = questionary.print(
            f"Warning: Could not determine columns for '{dataset_name}'. Enter manually.",
            style="fg:yellow",
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass

    select_prompt = questionary.select(
        "Select view type:",
        choices=[
            "columns (Global Column Scope)",
            "grouped (Grouped Iterative Scope)",
            "aggregate (Slice Aggregate Scope)",
            "predictor_target_correlation (Impact Scope)",
        ],
        default="columns (Global Column Scope)",
    )
    view_choice = select_prompt.ask()
    if view_choice is None:
        return None

    # Map choice to strategy name
    if view_choice.startswith("columns"):
        view = "columns"
    elif view_choice.startswith("grouped"):
        view = "grouped"
    elif view_choice.startswith("aggregate"):
        view = "aggregate"
    elif view_choice.startswith("predictor_target_correlation"):
        view = "predictor_target_correlation"
    else:
        view = "columns"

    view_args = {}

    if view == "grouped":
        select_prompt = questionary.select(
            "Select ID column:", choices=col_choices_with_na
        )
        id_col = select_prompt.ask()
        if id_col is None:
            return None
        if id_col == col_choices_with_na[0]:
            id_col = questionary.text("Enter ID column name manually:").ask()
        if id_col is None:
            return None
        view_args["id_col"] = id_col

        select_prompt = questionary.select(
            "Select order column:", choices=col_choices_with_na
        )
        order_col = select_prompt.ask()
        if order_col is None:
            return None
        if order_col == col_choices_with_na[0]:
            order_col = questionary.text("Enter order column name manually:").ask()
        if order_col is None:
            return None
        view_args["order_col"] = order_col

    elif view == "aggregate":
        text_prompt = questionary.text("Enter column range (e.g., col_start,col_end):")
        col_range = text_prompt.ask()
        if col_range is None:
            return None
        view_args["column_range"] = col_range

    elif view == "predictor_target_correlation":
        checkbox_prompt = questionary.checkbox(
            "Select columns to group by (optional):", choices=available_cols
        )
        group_by = checkbox_prompt.ask() or []
        if group_by is None:
            return None
        view_args["group_by_cols"] = group_by

        checkbox_prompt = questionary.checkbox(
            "Select predictor columns:", choices=available_cols
        )
        predictors = checkbox_prompt.ask() or []
        if predictors is None:
            return None
        view_args["predictor_cols"] = predictors

        target_choices = [c for c in available_cols if c not in predictors]
        checkbox_prompt = questionary.checkbox(
            "Select target columns:", choices=target_choices
        )
        targets = checkbox_prompt.ask() or []
        if targets is None:
            return None
        view_args["target_cols"] = targets

    all_registered_metrics = list(get_all_metrics().keys())
    default_metrics = []
    column_metrics_rules = []
    if not all_registered_metrics:
        print_result = questionary.print(
            "Warning: No metrics registered. Estimator will have no metrics.",
            style="fg:yellow",
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
    else:
        checkbox_prompt = questionary.checkbox(
            "Select default metrics (applied if no column rule matches):",
            choices=all_registered_metrics,
        )
        selected_default_metrics = checkbox_prompt.ask() or []
        if selected_default_metrics is None:
            return None

        # Process parameters for default metrics
        for m_name in selected_default_metrics:
            params = prompt_metric_parameters(m_name)
            if params:
                default_metrics.append({m_name: params})
            else:
                default_metrics.append(m_name)

        confirm_prompt = questionary.confirm(
            "Define column-specific metric rules?", default=False
        )
        define_rules = confirm_prompt.ask()
        if define_rules is None:
            return None

        if define_rules:
            while True:
                text_prompt = questionary.text(
                    "Enter column name/pattern/regex (or comma-separated list, or 'done'):"
                )
                cols_pattern_str = text_prompt.ask()
                if cols_pattern_str is None or cols_pattern_str.lower() == "done":
                    break
                cols_patterns = (
                    [p.strip() for p in cols_pattern_str.split(",")]
                    if "," in cols_pattern_str
                    else [cols_pattern_str.strip()]
                )

                checkbox_prompt = questionary.checkbox(
                    f"Select metrics for columns matching '{cols_pattern_str}':",
                    choices=all_registered_metrics,
                )
                selected_rule_metrics = checkbox_prompt.ask()
                if selected_rule_metrics is None:
                    break  # Treat cancel as done for inner loop

                if selected_rule_metrics:
                    # Process parameters for rule metrics
                    rule_metrics = []
                    for m_name in selected_rule_metrics:
                        params = prompt_metric_parameters(m_name)
                        if params:
                            rule_metrics.append({m_name: params})
                        else:
                            rule_metrics.append(m_name)

                    try:
                        column_metrics_rules.append(
                            ColumnMetricRule(cols=cols_patterns, metrics=rule_metrics)
                        )
                    except PydanticValidationError as e:
                        print_result = questionary.print(
                            f"Error in column rule definition: {e}", style="fg:red"
                        )
                        if print_result is not None:
                            try:
                                print_result.ask()
                            except Exception:
                                pass
                else:
                    print_result = questionary.print(
                        "No metrics selected for this rule. Skipping.",
                        style="fg:yellow",
                    )
                    if print_result is not None:
                        try:
                            print_result.ask()
                        except Exception:
                            pass

    # Collect all used metrics for threshold configuration
    all_used_metrics = []
    all_used_metrics.extend(default_metrics)
    for rule in column_metrics_rules:
        all_used_metrics.extend(rule.metrics)

    thresholds = prompt_thresholds(all_used_metrics)

    try:
        return AnalysisTask(
            name=name,
            dataset=dataset_name,
            view=view,
            strategy_options=view_args,
            default_metrics=default_metrics,
            column_metrics=column_metrics_rules,
            thresholds=thresholds,
        )
    except (PydanticValidationError, ConfigError) as e:
        questionary.print(
            f"Error creating estimator configuration: {e}", style="fg:red"
        )
        return None
