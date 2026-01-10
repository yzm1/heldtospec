from pathlib import Path
from typing import Literal

import questionary  # type: ignore
from pydantic import ValidationError as PydanticValidationError

from ...config import DataSourceDefinition, FileSource, JoinRule
from ..utils.inspection import inspect_file_schema


def prompt_file_spec(existing_aliases: list[str]) -> FileSource | None:
    """Interactively prompts for FileSource details."""
    path_prompt = questionary.path("Enter path to data file:")
    path_str = path_prompt.ask()  # Ask first
    if path_str is None:
        return None  # Handle cancellation

    path = Path(path_str)
    if not path.is_file():
        print_result = questionary.print(f"File not found: {path_str}", style="fg:red")
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
        return prompt_file_spec(existing_aliases)  # Retry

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
            try:
                print_result.ask()
            except Exception:
                pass
        return prompt_file_spec(existing_aliases)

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
        questionary.print(
            f"Error creating file spec configuration: {e}", style="fg:red"
        )
        return None


def prompt_dataset(existing_dataset_names: list[str]) -> DataSourceDefinition | None:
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
            try:
                print_result.ask()
            except Exception:
                pass
        return prompt_dataset(existing_dataset_names)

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
        file_spec = prompt_file_spec(file_aliases_in_ds)
        if file_spec:
            files.append(file_spec)
            file_aliases_in_ds.append(file_spec.alias)

    if not files:
        print_result = questionary.print(
            f"Dataset '{name}' must have at least one file.", style="fg:red"
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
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
                try:
                    print_result.ask()
                except Exception:
                    pass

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
                    if "." not in left_str or "." not in right_str:
                        print_result = questionary.print(
                            "Invalid key format. Use 'alias.column'.", style="fg:yellow"
                        )
                        if print_result is not None:
                            try:
                                print_result.ask()
                            except Exception:
                                pass
                        continue
                    joins.append(
                        JoinRule(left=left_str, right=right_str, how=how_choice)
                    )
                except PydanticValidationError as e:
                    print_result = questionary.print(
                        f"Error in join rule definition: {e}", style="fg:red"
                    )
                    if print_result is not None:
                        try:
                            print_result.ask()
                        except Exception:
                            pass
            else:
                print_result = questionary.print(
                    "Join rule incomplete. Skipping.", style="fg:yellow"
                )
                if print_result is not None:
                    try:
                        print_result.ask()
                    except Exception:
                        pass

    try:
        return DataSourceDefinition(name=name, files=files, join=joins)
    except PydanticValidationError as e:
        questionary.print(f"Error creating dataset configuration: {e}", style="fg:red")
        return None
