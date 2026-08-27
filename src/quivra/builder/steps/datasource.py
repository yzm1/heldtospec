from pathlib import Path
from typing import Literal

import questionary  # type: ignore
from pydantic import ValidationError as PydanticValidationError

from ...config import DatabaseSource, DataSourceDefinition, FileSource, JoinRule
from ..utils.inspection import inspect_file_schema

ColumnSelection = list[str] | Literal["All", "None"]


def _prompt_path_and_alias(existing_aliases: list[str]) -> tuple[Path, str] | None:
    """Prompt until a real path and unique alias are supplied."""
    while True:
        path_str = questionary.path("Enter path to data file:").ask()
        if path_str is None:
            return None
        path = Path(path_str)
        if not path.is_file():
            questionary.print(f"File not found: {path_str}", style="fg:red")
            continue
        default_alias = path.stem.replace(" ", "_").replace("-", "_")
        alias = questionary.text(
            f"Enter alias for this file (default: '{default_alias}'):",
            default=default_alias,
        ).ask()
        if alias is None:
            return None
        alias = str(alias) or default_alias
        if alias in existing_aliases:
            questionary.print(
                f"Alias '{alias}' already used. Choose another.", style="fg:red"
            )
            continue
        return path, alias


def _prompt_columns(available: list[str]) -> tuple[bool, ColumnSelection]:
    """Return whether prompting completed and the selected column policy."""
    choice = questionary.select(
        "Select columns to load:",
        choices=["All", "None (existence check only)", "Specify list"],
        default="All",
    ).ask()
    if choice is None:
        return False, "All"
    if choice == "None (existence check only)":
        return True, "None"
    if choice != "Specify list":
        return True, "All"
    if available:
        selected = questionary.checkbox("Choose columns:", choices=available).ask()
        if selected is None:
            return False, "All"
        return True, list(selected) if selected else "None"
    raw = questionary.text(
        "Enter comma-separated column names (no spaces):"
    ).ask()
    if raw is None:
        return False, "All"
    return True, [part.strip() for part in str(raw).split(",")] if raw else "None"


def _prompt_renames(
    columns: ColumnSelection, available: list[str]
) -> tuple[bool, dict[str, str]]:
    """Prompt for optional column renames."""
    candidates = columns if isinstance(columns, list) else available if columns == "All" else []
    do_rename = questionary.confirm("Rename any columns?", default=False).ask()
    if do_rename is None:
        return False, {}
    renamed: dict[str, str] = {}
    while candidates and do_rename:
        old_name = questionary.select(
            "Column to rename (or 'Done'):", choices=[*sorted(candidates), "Done"]
        ).ask()
        if old_name is None or old_name == "Done":
            break
        new_name = questionary.text(f"New name for '{old_name}':").ask()
        if new_name is None:
            break
        if new_name:
            renamed[str(old_name)] = str(new_name)
    return True, renamed


def _prompt_row_query() -> tuple[bool, str | None]:
    do_filter = questionary.confirm(
        "Add a row filter query (Polars SQL expression)?", default=False
    ).ask()
    if do_filter is None:
        return False, None
    if not do_filter:
        return True, None
    query = questionary.text(
        "Enter Polars SQL row filter (e.g., \"my_col > 10 AND other_col = 'val'\"):",
        multiline=False,
    ).ask()
    return (False, None) if query is None else (True, str(query) or None)


def _prompt_json_options(
    path: Path, available: list[str]
) -> tuple[bool, str | None, list[str] | None]:
    """Prompt for nested JSON data or JSON-string columns."""
    if path.suffix.lower() == ".json":
        nested = questionary.confirm(
            "Is the data nested within the JSON (e.g., under 'results.users')?",
            default=False,
        ).ask()
        if nested is None:
            return False, None, None
        if not nested:
            return True, None, None
        data_path = questionary.text(
            "Enter dot-separated path to data array/object:"
        ).ask()
        return (
            (False, None, None)
            if data_path is None
            else (True, str(data_path) or None, None)
        )

    has_json_columns = questionary.confirm(
        "Are there any columns containing JSON strings to normalize/expand?",
        default=False,
    ).ask()
    if has_json_columns is None:
        return False, None, None
    if not has_json_columns:
        return True, None, None
    manual = "(Enter manually)"
    selected = questionary.checkbox(
        "Select columns with JSON strings:", choices=available or [manual]
    ).ask()
    if selected is None:
        return False, None, None
    if not selected:
        return True, None, None
    if manual not in selected:
        return True, None, list(selected)
    raw = questionary.text(
        "Enter comma-separated names of columns with JSON strings:"
    ).ask()
    if raw is None:
        return False, None, None
    normalized = [part.strip() for part in str(raw).split(",")] if raw else None
    return True, None, normalized


def prompt_file_spec(existing_aliases: list[str]) -> FileSource | None:
    """Interactively prompt for one file source."""
    identity = _prompt_path_and_alias(existing_aliases)
    if identity is None:
        return None
    path, alias = identity
    available = inspect_file_schema(str(path))
    if not available:
        proceed = questionary.confirm(
            f"Could not determine columns for {path}. Continue anyway?",
            default=False,
        ).ask()
        if not proceed:
            return None
    completed, columns = _prompt_columns(available)
    if not completed:
        return None
    completed, renames = _prompt_renames(columns, available)
    if not completed:
        return None
    completed, row_query = _prompt_row_query()
    if not completed:
        return None
    completed, data_path, json_columns = _prompt_json_options(path, available)
    if not completed:
        return None
    try:
        return FileSource(
            alias=alias,
            path=str(path),
            cols=columns,
            rename=renames,
            row_query=row_query,
            data_path=data_path,
            json_columns_to_normalize=json_columns,
        )
    except PydanticValidationError as exc:
        questionary.print(
            f"Error creating file spec configuration: {exc}", style="fg:red"
        )
        return None


def prompt_dataset(existing_dataset_names: list[str]) -> DataSourceDefinition | None:
    """Interactively prompt for a data source and its join rules."""
    while True:
        name = questionary.text("Enter dataset name:").ask()
        if name is None:
            return None
        if name in existing_dataset_names:
            questionary.print(f"Dataset name '{name}' already exists.", style="fg:red")
            continue
        break

    files: list[FileSource] = []
    aliases: list[str] = []
    while True:
        add_another = questionary.confirm(
            f"Add a file spec to dataset '{name}'?", default=not files
        ).ask()
        if not add_another:
            break
        file_spec = prompt_file_spec(aliases)
        if file_spec:
            files.append(file_spec)
            aliases.append(file_spec.alias)
    if not files:
        questionary.print(
            f"Dataset '{name}' must have at least one file.", style="fg:red"
        )
        return None

    joins: list[JoinRule] = []
    while len(files) > 1:
        add_join = questionary.confirm(
            f"Add a join rule for dataset '{name}'?", default=not joins
        ).ask()
        if not add_join:
            break
        questionary.print(
            "Available file aliases: " + ", ".join(aliases), style="fg:cyan"
        )
        left = questionary.text("Left join key (format: alias.column):").ask()
        if left is None:
            break
        right = questionary.text("Right join key (format: alias.column):").ask()
        if right is None:
            break
        how = questionary.select(
            "Join type:",
            choices=["inner", "left", "right", "full", "cross", "semi", "anti"],
            default="inner",
        ).ask()
        if how is None:
            break
        if not left or not right:
            questionary.print("Join rule incomplete. Skipping.", style="fg:yellow")
            continue
        if "." not in left or "." not in right:
            questionary.print(
                "Invalid key format. Use 'alias.column'.", style="fg:yellow"
            )
            continue
        try:
            joins.append(JoinRule(left=left, right=right, how=how))
        except PydanticValidationError as exc:
            questionary.print(
                f"Error in join rule definition: {exc}", style="fg:red"
            )

    try:
        source_files: list[FileSource | DatabaseSource] = list(files)
        return DataSourceDefinition(name=name, files=source_files, join=joins)
    except PydanticValidationError as exc:
        questionary.print(
            f"Error creating dataset configuration: {exc}", style="fg:red"
        )
        return None
