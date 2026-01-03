# --- src/quivra/builder/interactive.py ---

from pathlib import Path
from typing import Any, List, Literal, Optional, Union

import polars as pl
import questionary  # type: ignore
import yaml

# FIXED: Import PydanticValidationError directly
from pydantic import ValidationError as PydanticValidationError

# Use relative imports assuming this is run as part of the quivra package
from ..config import (
    AnalysisTask,
    ColumnMetricRule,
    DataSourceDefinition,
    FileSource,
    JoinRule,
    RootConfig,
    ThresholdRule,
)
from ..errors import ConfigError
from ..log import logger
from ..registry import get_all_metrics, get_metric_metadata


# --- File Inspection ---
def inspect_file_schema(
    file_path_str: str, file_type_hint: str | None = None
) -> list[str]:
    """Tries to read the first few rows of a file to get its schema/headers."""
    path = Path(file_path_str)
    if not path.is_file():
        # Use questionary's print method for styled output
        # FIXED: Check return before calling .ask()
        print_result = questionary.print(
            f"Error: File not found at '{file_path_str}'", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()  # Only call ask if not cancelled
        return []

    n_rows_inspect = 10
    df: pl.DataFrame | None = None
    try:
        suffix = path.suffix.lower()
        if file_type_hint == "csv" or (not file_type_hint and suffix == ".csv"):
            df = pl.scan_csv(
                path,
                infer_schema_length=n_rows_inspect,
                n_rows=n_rows_inspect,
                ignore_errors=True,
            ).fetch()
        elif file_type_hint == "json" or (not file_type_hint and suffix == ".json"):
            # FIXED: Removed invalid n_rows argument
            df = pl.read_json(
                path
            )  # Read full JSON for schema, then potentially head()
            if df is not None:
                df = df.head(n_rows_inspect)  # Limit rows after reading if needed
        else:
            print_result = questionary.print(
                f"Unsupported file type '{suffix}' for inspection or type hint '{file_type_hint}'.",
                style="fg:yellow",
            )
            if print_result is not None:
                print_result.ask()
            return []

        return df.columns if df is not None else []
    except Exception as e:
        print_result = questionary.print(
            f"Error inspecting file '{file_path_str}': {e}", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return []


# --- Builder Functions ---


def _prompt_file_spec(existing_aliases: list[str]) -> FileSource | None:
    """Interactively prompts for FileSource details."""
    path_prompt = questionary.path("Enter path to data file:")
    path_str = path_prompt.ask()  # Ask first
    if path_str is None:
        return None  # Handle cancellation

    path = Path(path_str)
    if not path.is_file():
        print_result = questionary.print(f"File not found: {path_str}", style="fg:red")
        if print_result is not None:
            print_result.ask()
        return _prompt_file_spec(existing_aliases)  # Retry

    default_alias = path.stem.replace(" ", "_").replace("-", "_")
    alias_prompt = questionary.text(
        f"Enter alias for this file (default: '{default_alias}'):",
        default=default_alias,
    )
    alias = alias_prompt.ask()
    if alias is None:
        return None  # Handle cancellation
    if not alias:
        alias = default_alias
    if alias in existing_aliases:
        print_result = questionary.print(
            f"Alias '{alias}' already used. Choose another.", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return _prompt_file_spec(existing_aliases)

    available_cols = inspect_file_schema(path_str)
    if not available_cols:
        confirm_prompt = questionary.confirm(
            f"Could not determine columns for {path_str}. Continue anyway?",
            default=False,
        )
        continue_anyway = confirm_prompt.ask()
        if continue_anyway is None or not continue_anyway:
            return None

    cols_prompt = questionary.select(
        "Select columns to load:",
        choices=["All", "None (existence check only)", "Specify list"],
        default="All",
    )
    cols_choice = cols_prompt.ask()
    if cols_choice is None:
        return None

    cols_val: list[str] | Literal["All", "None"] = "All"
    if cols_choice == "None (existence check only)":
        cols_val = "None"
    elif cols_choice == "Specify list":
        if available_cols:
            checkbox_prompt = questionary.checkbox(
                "Choose columns:", choices=available_cols
            )
            selected = checkbox_prompt.ask()
            if selected is None:
                return None  # Handle cancellation
            cols_val = selected if selected else "None"
        else:
            text_prompt = questionary.text(
                "Enter comma-separated column names (no spaces):"
            )
            cols_val_str = text_prompt.ask()
            if cols_val_str is None:
                return None  # Handle cancellation
            cols_val = (
                [c.strip() for c in cols_val_str.split(",")] if cols_val_str else "None"
            )

    rename_dict = {}
    cols_available_for_rename = []
    if isinstance(cols_val, list):
        cols_available_for_rename = cols_val
    elif cols_val == "All" and available_cols:
        cols_available_for_rename = available_cols

    confirm_rename_prompt = questionary.confirm("Rename any columns?", default=False)
    do_rename = confirm_rename_prompt.ask()
    if do_rename is None:
        return None  # Handle cancellation

    if cols_available_for_rename and do_rename:
        while True:
            choices_with_done = sorted(cols_available_for_rename) + ["Done"]
            select_prompt = questionary.select(
                "Column to rename (or 'Done'):", choices=choices_with_done
            )
            old_name = select_prompt.ask()
            if old_name is None or old_name == "Done":
                break
            text_prompt = questionary.text(f"New name for '{old_name}':")
            new_name = text_prompt.ask()
            if new_name is None:
                break  # Treat cancel as Done
            if new_name:
                rename_dict[old_name] = new_name

    row_query_str = None
    confirm_filter_prompt = questionary.confirm(
        "Add a row filter query (Polars SQL expression)?", default=False
    )
    do_filter = confirm_filter_prompt.ask()
    if do_filter is None:
        return None  # Handle cancellation
    if do_filter:
        text_prompt = questionary.text(
            "Enter Polars SQL row filter (e.g., \"my_col > 10 AND other_col = 'val'\"):",
            multiline=False,
        )
        row_query_str = text_prompt.ask()
        if row_query_str is None:
            return None  # Handle cancellation

    data_path_str = None
    json_cols_to_norm_list = None
    if path.suffix.lower() == ".json":
        confirm_nested_prompt = questionary.confirm(
            "Is the data nested within the JSON (e.g., under 'results.users')?",
            default=False,
        )
        is_nested = confirm_nested_prompt.ask()
        if is_nested is None:
            return None
        if is_nested:
            text_prompt = questionary.text(
                "Enter dot-separated path to data array/object:"
            )
            data_path_str = text_prompt.ask()
            if data_path_str is None:
                return None
    else:
        confirm_json_col_prompt = questionary.confirm(
            "Are there any columns containing JSON strings to normalize/expand?",
            default=False,
        )
        has_json_cols = confirm_json_col_prompt.ask()
        if has_json_cols is None:
            return None
        if has_json_cols:
            choices_for_json_norm = (
                available_cols if available_cols else ["(Enter manually)"]
            )
            checkbox_prompt = questionary.checkbox(
                "Select columns with JSON strings:", choices=choices_for_json_norm
            )
            selected_json_cols = checkbox_prompt.ask()
            if selected_json_cols is None:
                return None
            if selected_json_cols:
                if "(Enter manually)" in selected_json_cols:
                    text_prompt = questionary.text(
                        "Enter comma-separated names of columns with JSON strings:"
                    )
                    json_cols_str = text_prompt.ask()
                    if json_cols_str is None:
                        return None
                    json_cols_to_norm_list = (
                        [c.strip() for c in json_cols_str.split(",")]
                        if json_cols_str
                        else None
                    )
                else:
                    json_cols_to_norm_list = selected_json_cols

    try:
        return FileSource(
            alias=alias,
            path=path_str,
            cols=cols_val,
            rename=rename_dict,
            row_query=row_query_str or None,
            data_path=data_path_str or None,
            json_columns_to_normalize=json_cols_to_norm_list or None,
        )
    except PydanticValidationError as e:
        print_result = questionary.print(
            f"Error creating file spec configuration: {e}", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return None


def _prompt_dataset(existing_dataset_names: list[str]) -> DataSourceDefinition | None:
    """Interactively prompts for DataSourceDefinition details (name, files, joins)."""
    text_prompt = questionary.text("Enter dataset name:")
    name = text_prompt.ask()
    if name is None:
        return None
    if name in existing_dataset_names:
        print_result = questionary.print(
            f"Dataset name '{name}' already exists.", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return _prompt_dataset(existing_dataset_names)

    files: list[FileSource] = []
    file_aliases_in_ds: list[str] = []
    while True:
        confirm_prompt = questionary.confirm(
            f"Add a file spec to dataset '{name}'?",
            default=bool(not files),
        )
        add_another = confirm_prompt.ask()
        if add_another is None or not add_another:
            break
        file_spec = _prompt_file_spec(file_aliases_in_ds)
        if file_spec:
            files.append(file_spec)
            file_aliases_in_ds.append(file_spec.alias)

    if not files:
        print_result = questionary.print(
            f"Dataset '{name}' must have at least one file.", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return None

    joins: list[JoinRule] = []
    if len(files) > 1:
        while True:
            confirm_prompt = questionary.confirm(
                f"Add a join rule for dataset '{name}'?",
                default=bool(not joins),
            )
            add_join = confirm_prompt.ask()
            if add_join is None or not add_join:
                break

            print_result = questionary.print(
                "Available file aliases: " + ", ".join(file_aliases_in_ds),
                style="fg:cyan",
            )
            if print_result is not None:
                print_result.ask()

            left_prompt = questionary.text("Left join key (format: alias.column):")
            left_str = left_prompt.ask()
            if left_str is None:
                break

            right_prompt = questionary.text("Right join key (format: alias.column):")
            right_str = right_prompt.ask()
            if right_str is None:
                break

            how_prompt = questionary.select(
                "Join type:",
                choices=["inner", "left", "right", "outer", "cross", "semi", "anti"],
                default="inner",
            )
            how_choice = how_prompt.ask()
            if how_choice is None:
                break

            if left_str and right_str and how_choice:
                try:
                    # FIXED: Combine nested ifs (SIM102)
                    if "." not in left_str or "." not in right_str:
                        print_result = questionary.print(
                            "Invalid key format. Use 'alias.column'.", style="fg:yellow"
                        )
                        if print_result is not None:
                            print_result.ask()
                        continue
                    joins.append(
                        JoinRule(left=left_str, right=right_str, how=how_choice)
                    )
                except PydanticValidationError as e:
                    print_result = questionary.print(
                        f"Error in join rule definition: {e}", style="fg:red"
                    )
                    if print_result is not None:
                        print_result.ask()
            else:
                print_result = questionary.print(
                    "Join rule incomplete. Skipping.", style="fg:yellow"
                )
                if print_result is not None:
                    print_result.ask()

    try:
        return DataSourceDefinition(name=name, files=files, join=joins)
    except PydanticValidationError as e:
        print_result = questionary.print(
            f"Error creating dataset configuration: {e}", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return None


def _get_available_columns_for_estimator(
    config: RootConfig, dataset_name: str
) -> list[str]:
    """Heuristically determines available columns for an estimator's dataset."""
    dataset_def = next(
        (ds for ds in config.data_sources if ds.name == dataset_name), None
    )
    if not dataset_def:
        return []
    all_cols = set()
    for fs in dataset_def.files:
        try:
            initial_cols = inspect_file_schema(fs.path)
            if not initial_cols:
                continue
            current_cols = set()
            if fs.cols == "All":
                current_cols.update(initial_cols)
            elif isinstance(fs.cols, list):
                current_cols.update(c for c in fs.cols if c in initial_cols)
            renamed_cols = {fs.rename.get(c, c) for c in current_cols}
            all_cols.update(renamed_cols)
            if fs.json_columns_to_normalize:
                for norm_col in fs.json_columns_to_normalize:
                    if norm_col in renamed_cols:
                        all_cols.add(f"{norm_col}_<field1>")
                        all_cols.add(f"{norm_col}_<field2>")
        except Exception as e:
            logger.debug(
                f"Ignoring error during heuristic column gathering for {fs.alias}: {e}"
            )
            pass
    return sorted(list(all_cols))


def _prompt_metric_parameters(metric_name: str) -> dict[str, Any] | None:
    """Prompts for parameters if the metric requires them."""
    try:
        metadata = get_metric_metadata(metric_name)
    except Exception:
        return None

    if not metadata.parameters:
        return None

    params = {}
    print_result = questionary.print(
        f"Configuring parameters for '{metric_name}':", style="fg:cyan"
    )
    if print_result is not None:
        print_result.ask()

    for param_name, param_info in metadata.parameters.items():
        p_type = param_info.get("type", "str")
        default_val = param_info.get("default")
        is_required = param_info.get("required", True)

        prompt_text = f"  {param_name} ({p_type})"
        if not is_required:
            prompt_text += f" [default: {default_val}]"

        while True:
            val_str = questionary.text(prompt_text + ":").ask()
            if val_str is None:  # Cancelled
                return None

            if not val_str and not is_required:
                # Use default
                if default_val is not None:
                    params[param_name] = default_val
                break

            if not val_str and is_required:
                print("  Value is required.")
                continue

            # Type conversion
            try:
                if p_type == "int":
                    params[param_name] = int(val_str)
                elif p_type == "float":
                    params[param_name] = float(val_str)
                elif p_type == "bool":
                    params[param_name] = val_str.lower() in ("true", "yes", "1", "t")
                else:
                    params[param_name] = val_str
                break
            except ValueError:
                print(f"  Invalid value for type {p_type}.")

    return params


def _prompt_thresholds(metrics: list[str | dict]) -> dict[str, ThresholdRule]:
    """Prompts for thresholds for the selected metrics."""
    thresholds = {}

    # Extract simple names from metrics list (which might contain dicts for parameterized ones)
    metric_names = []
    for m in metrics:
        if isinstance(m, str):
            metric_names.append(m)
        elif isinstance(m, dict):
            metric_names.extend(m.keys())

    if not metric_names:
        return {}

    confirm_prompt = questionary.confirm(
        "Do you want to define quality thresholds?", default=False
    )
    if not confirm_prompt.ask():
        return {}

    checkbox_prompt = questionary.checkbox(
        "Select metrics to add thresholds for:", choices=metric_names
    )
    selected_metrics = checkbox_prompt.ask()
    if not selected_metrics:
        return {}

    for m_name in selected_metrics:
        print_result = questionary.print(f"Thresholds for '{m_name}':", style="fg:cyan")
        if print_result:
            print_result.ask()

        min_val = questionary.text("  Min value (leave empty to skip):").ask()
        max_val = questionary.text("  Max value (leave empty to skip):").ask()
        eq_val = questionary.text("  Exact match value (leave empty to skip):").ask()

        rule_args = {}
        if min_val:
            try:
                rule_args["min"] = float(min_val)
            except ValueError:
                pass
        if max_val:
            try:
                rule_args["max"] = float(max_val)
            except ValueError:
                pass
        if eq_val:
            try:
                rule_args["eq"] = float(eq_val)
            except ValueError:
                pass

        if rule_args:
            thresholds[m_name] = ThresholdRule(**rule_args)

    return thresholds


def _prompt_estimator(config: RootConfig) -> AnalysisTask | None:
    """Interactively prompts for AnalysisTask details."""
    if not config.data_sources:
        print_result = questionary.print(
            "No datasets defined. Please add a dataset first.", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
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
            print_result.ask()
        return _prompt_estimator(config)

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
            print_result.ask()
    else:
        print_result = questionary.print(
            f"Warning: Could not determine columns for '{dataset_name}'. Enter manually.",
            style="fg:yellow",
        )
        if print_result is not None:
            print_result.ask()

    select_prompt = questionary.select(
        "Select view type:",
        choices=[
            "columns (Global Column View)",
            "grouped (Grouped Iterative View)",
            "aggregate (Slice Aggregate View)",
            "predictor_target_correlation (Impact View)",
        ],
        default="columns (Global Column View)",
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
            print_result.ask()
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
            params = _prompt_metric_parameters(m_name)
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
                        params = _prompt_metric_parameters(m_name)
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
                            print_result.ask()
                else:
                    print_result = questionary.print(
                        "No metrics selected for this rule. Skipping.",
                        style="fg:yellow",
                    )
                    if print_result is not None:
                        print_result.ask()

    # Collect all used metrics for threshold configuration
    all_used_metrics = []
    all_used_metrics.extend(default_metrics)
    for rule in column_metrics_rules:
        all_used_metrics.extend(rule.metrics)

    thresholds = _prompt_thresholds(all_used_metrics)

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
        print_result = questionary.print(
            f"Error creating estimator configuration: {e}", style="fg:red"
        )
        if print_result is not None:
            print_result.ask()
        return None


# --- Main Builder Loop ---
def run_interactive_builder(output_config_path: Path | None = None):
    """Main function to run the interactive YAML builder."""
    logger.info(
        f"Starting interactive YAML builder. Target file: {output_config_path or 'Not specified'}"
    )
    config = RootConfig()
    initial_load_path = output_config_path
    if initial_load_path and initial_load_path.exists():
        confirm_prompt = questionary.confirm(
            f"Load existing configuration from '{initial_load_path}'?", default=True
        )
        load_existing = confirm_prompt.ask()
        if load_existing is None:
            return  # Handle cancel
        if load_existing:
            try:
                cfg_data = yaml.safe_load(initial_load_path.read_text(encoding="utf-8"))
                if cfg_data:
                    config = RootConfig.model_validate(cfg_data)
                    print_result = questionary.print(
                        f"Loaded {len(config.data_sources)} dataset(s) and {len(config.analysis_tasks)} estimator(s).",
                        style="fg:green",
                    )
                    if print_result is not None:
                        print_result.ask()
                else:
                    print_result = questionary.print(
                        f"Config file '{initial_load_path}' is empty. Starting fresh.",
                        style="fg:yellow",
                    )
                    if print_result is not None:
                        print_result.ask()
            except (yaml.YAMLError, PydanticValidationError, Exception) as e:
                print_result = questionary.print(
                    f"Error loading config: {e}. Starting fresh.", style="fg:red"
                )
                if print_result is not None:
                    print_result.ask()
                config = RootConfig()

    while True:
        select_prompt = questionary.select(
            "Quivra Config Builder - Main Menu:",
            choices=[
                "Manage Datasets",
                "Manage Estimators",
                "View Current Config",
                "Save Config and Exit",
                "Exit Without Saving",
            ],
            qmark="🛠️",
        )
        action = select_prompt.ask()
        if action is None:
            confirm_prompt = questionary.confirm(
                "Exit builder without saving?", default=False
            )
            exit_confirm = confirm_prompt.ask()
            if exit_confirm:
                break
            else:
                continue

        if action == "Manage Datasets":
            select_prompt = questionary.select(
                "Dataset Management:", choices=["Add New", "List", "Back"]
            )
            ds_action = select_prompt.ask()
            if ds_action is None:
                continue
            if ds_action == "Add New":
                new_ds = _prompt_dataset([ds.name for ds in config.data_sources])
                if new_ds:
                    config.data_sources.append(new_ds)
            elif ds_action == "List":
                print_result = questionary.print("Defined Datasets:", style="fg:bold")
                if print_result is not None:
                    print_result.ask()
                if config.data_sources:
                    for i, ds in enumerate(config.data_sources):
                        print_result = questionary.print(
                            f" {i + 1}. {ds.name} ({len(ds.files)} files, {len(ds.join)} joins)",
                            style="fg:cyan",
                        )
                        if print_result is not None:
                            print_result.ask()
                else:
                    print_result = questionary.print(
                        "No datasets defined.", style="fg:yellow"
                    )
                    if print_result is not None:
                        print_result.ask()

        elif action == "Manage Estimators":
            select_prompt = questionary.select(
                "Estimator Management:", choices=["Add New", "List", "Back"]
            )
            est_action = select_prompt.ask()
            if est_action is None:
                continue
            if est_action == "Add New":
                new_est = _prompt_estimator(config)
                if new_est:
                    config.analysis_tasks.append(new_est)
            elif est_action == "List":
                print_result = questionary.print("Defined Estimators:", style="fg:bold")
                if print_result is not None:
                    print_result.ask()
                if config.analysis_tasks:
                    for i, est in enumerate(config.analysis_tasks):
                        print_result = questionary.print(
                            f" {i + 1}. {est.name} (dataset: {est.data_source_name}, view: {est.data_view_strategy})",
                            style="fg:cyan",
                        )
                        if print_result is not None:
                            print_result.ask()
                else:
                    print_result = questionary.print(
                        "No estimators defined.", style="fg:yellow"
                    )
                    if print_result is not None:
                        print_result.ask()

        elif action == "View Current Config":
            try:
                config_dict = config.model_dump(
                    mode="json", exclude_none=True, exclude_defaults=False
                )
                yaml_str = yaml.dump(
                    config_dict, sort_keys=False, indent=2, default_flow_style=False
                )
                print_result = questionary.print(
                    "\n--- Current Configuration ---", style="fg:bold"
                )
                if print_result is not None:
                    print_result.ask()
                print_result = questionary.print(yaml_str, style="fg:grey")
                if print_result is not None:
                    print_result.ask()
                print_result = questionary.print(
                    "--- End Configuration ---", style="fg:bold"
                )
                if print_result is not None:
                    print_result.ask()
            except Exception as e:
                print_result = questionary.print(
                    f"Error generating config view: {e}", style="fg:red"
                )
                if print_result is not None:
                    print_result.ask()

        elif action == "Save Config and Exit":
            save_path = output_config_path
            if not save_path:
                path_prompt = questionary.path(
                    "Enter path to save configuration YAML:", default="config.yaml"
                )
                save_path_str = path_prompt.ask()
                if save_path_str is None:
                    print_result = questionary.print(
                        "Save cancelled.", style="fg:yellow"
                    )
                    if print_result is not None:
                        print_result.ask()
                    continue
                save_path = Path(save_path_str)

            try:
                RootConfig.model_validate(config.model_dump())
                config_dict_to_save = config.model_dump(
                    mode="json", exclude_none=True, exclude_defaults=False
                )
                save_path.parent.mkdir(parents=True, exist_ok=True)
                with open(save_path, "w", encoding="utf-8") as f:
                    yaml.dump(
                        config_dict_to_save,
                        f,
                        sort_keys=False,
                        indent=2,
                        default_flow_style=False,
                    )
                print_result = questionary.print(
                    f"Configuration successfully saved to {save_path}", style="fg:green"
                )
                if print_result is not None:
                    print_result.ask()
                break
            except (PydanticValidationError, ConfigError) as e:
                print_result = questionary.print(
                    f"Configuration is invalid, cannot save: {e}", style="fg:red"
                )
                if print_result is not None:
                    print_result.ask()
            except Exception as e:
                print_result = questionary.print(
                    f"Error saving configuration to {save_path}: {e}", style="fg:red"
                )
                if print_result is not None:
                    print_result.ask()

        elif action == "Exit Without Saving":
            confirm_prompt = questionary.confirm(
                "Discard changes and exit?", default=False
            )
            exit_confirm = confirm_prompt.ask()
            if exit_confirm:
                break

    logger.info("Interactive YAML builder session finished.")
