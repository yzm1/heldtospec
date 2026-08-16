from pathlib import Path

import questionary  # type: ignore

from ...config import RootConfig
from ...log import logger
from .prompts import safe_print


# --- File Inspection ---
def inspect_file_schema(
    file_path_str: str, file_type_hint: str | None = None
) -> list[str]:
    """Tries to read the first few rows of a file to get its schema/headers."""
    path = Path(file_path_str)
    if not path.is_file():
        # Use questionary's print method for styled output
        print_result = questionary.print(
            f"Error: File not found at '{file_path_str}'", style="fg:red"
        )
        safe_print(print_result)
        return []

    # Ask the ingest layer, rather than keeping a second list of formats here.
    #
    # This used to be a hand-written elif chain covering csv/parquet/jsonl/arrow
    # with a blind `pl.scan_csv` fallback for everything else. The fallback does
    # not fail on non-tabular input - it happily parses anything - so a `.json`
    # file, which ingest supports through `JsonPlugin`, produced column names
    # like `['[{"id": 1', ' "name": "alice"}']`. Those were then offered to the
    # user as columns to load and written into the generated config.
    #
    # The formats ingest supports are decided by the plugin registry and the
    # loader registry, and both are extensible at runtime (entry points), so no
    # hardcoded list here can stay correct. Delegating removes the drift rather
    # than adding one more branch to it.
    try:
        from ...config import FileSource
        from ...ingest.registry import registry as source_registry

        source = FileSource(alias="_schema_inspect", path=file_path_str)
        plugin = source_registry.get_plugin(source)
        if plugin is None:
            logger.debug("No ingest plugin handles '%s'", file_path_str)
            print_result = questionary.print(
                f"Unsupported file type for schema inspection: '{path.name}'",
                style="fg:yellow",
            )
            safe_print(print_result)
            return []

        # collect_schema() reads only what the format needs to know its
        # columns; for scan-based loaders that is metadata, not the data.
        return list(plugin.load(source).collect_schema().names())
    except Exception as e:
        logger.debug("Schema inspection failed for %s", file_path_str, exc_info=True)
        print_result = questionary.print(
            f"Warning: Could not infer schema: {e}", style="fg:yellow"
        )
        safe_print(print_result)
        return []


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

            rename_map = fs.rename if fs.rename else {}
            renamed_cols = {rename_map.get(c, c) for c in current_cols}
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
