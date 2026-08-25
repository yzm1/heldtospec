import difflib
import pathlib
from typing import Any, cast

import polars as pl
from polars.exceptions import PolarsError

from ..cancellation import CancellationToken
from ..config import DatabaseSource, FileSource
from ..errors import ConfigError, DataIngestError, FileNotFoundError_
from ..log import logger
from ..progress import ProgressCallback
from ..retry import RetryPolicy, execute_with_retry
from ..sampling import DataSampler, SamplingConfig
from ..timeout import NullTimeoutContext, TimeoutContext

# Import loaders to trigger registration
# Import plugins to ensure they are registered
from . import arrow as arrow
from . import avro as avro
from . import csv as csv
from . import delta as delta
from . import duckdb as duckdb
from . import excel as excel
from . import iceberg as iceberg
from . import jsonl as jsonl
from . import parquet as parquet
from . import plugins as plugins
from . import sqlite as sqlite
from . import toml as toml
from . import tsv as tsv
from . import xml as xml
from .cache import SCHEMA_CACHE, clear_file_cache, is_caching_disabled
from .registry import registry
from .utils import (
    _apply_data_path,
    _get_extension,
    _is_glob_pattern,
    _is_remote_path,
    _safe_json_loads,
    _suggest_similar_files,
    _validate_column_names,
)


def load_source(
    source: FileSource | DatabaseSource,
    *,
    cancellation_token: CancellationToken | None = None,
    on_progress: ProgressCallback | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
) -> pl.LazyFrame:
    """Loads, processes (select, rename, filter, normalize), and returns a LazyFrame.

    Args:
        source: The file or database source configuration
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation
        retry_policy: Optional retry policy for transient errors (mostly for remote sources)
        sampling_config: Optional global sampling configuration.
                         If source has its own sampling, it takes precedence (or merges?).
                         For now, we'll assume source config beats global if both present.

    Returns:
        A Polars LazyFrame with the loaded and processed data
    """
    # `--no-cache` used to set QUIVRA_FILE_CACHE_SIZE=0 from cli/main.py, long
    # after `ingest.cache` had read that variable into `CACHE_SIZE` and the
    # `@lru_cache` decorators had consumed it. So the flag changed nothing
    # while logging "File caching disabled (--no-cache)":
    #
    #   CACHE_SIZE at import time: 32
    #   after --no-cache sets the env var: 32 (module constant already bound)
    #   with --no-cache in effect: 1 row -> file grown -> 1 (STALE)
    #
    # Checking the flag here, at the one chokepoint every load passes through,
    # makes it mean what it says without rewriting fifteen decorators.
    if is_caching_disabled():
        clear_file_cache()

    # Check for early cancellation
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()

    # Check for timeout
    if timeout_ctx is not None:
        timeout_ctx.check()

    lf: pl.LazyFrame | None = None

    # Common validation for FileSource
    if isinstance(source, FileSource):
        fs = source
        logger.info("Loading file (alias: '%s') from path: '%s'", fs.alias, fs.path)

        is_remote = _is_remote_path(fs.path)
        is_glob = _is_glob_pattern(fs.path)
        file_path = pathlib.Path(fs.path)

        if not is_remote and not is_glob:
            if not file_path.exists():
                suggestions = _suggest_similar_files(file_path)
                error_msg = f"File not found: {file_path} (alias: '{fs.alias}')"
                if suggestions:
                    error_msg += "\n\nDid you mean one of these?\n  " + "\n  ".join(
                        suggestions
                    )
                raise FileNotFoundError_(error_msg)
            extension = _get_extension(fs.path)
            table_directory = file_path.is_dir() and extension in {
                ".delta",
                ".iceberg",
            }
            if not file_path.is_file() and not table_directory:
                raise FileNotFoundError_(
                    f"Path is not a file: {file_path} (alias: '{fs.alias}')"
                )
        elif is_glob and not is_remote:
            logger.debug(
                "Path '%s' contains glob wildcards; skipping direct file existence check.",
                fs.path,
            )

    # Find a plugin to handle the source
    plugin = registry.get_plugin(source)
    if not plugin:
        if isinstance(source, FileSource):
            file_suffix = _get_extension(source.path)
            raise ConfigError(
                f"Unsupported file type '{file_suffix}' for: {source.path} (alias: '{source.alias}')"
            )
        else:
            raise ConfigError(f"Unknown source type: {type(source)}")

    def _do_load() -> pl.LazyFrame:
        # Inner function to wrap with retry logic.
        #
        # `collect_schema()` is called *here*, inside the retried body, and not
        # left to the caller. `plugin.load()` returns a LazyFrame - for a remote
        # source `pl.scan_parquet("s3://...")` builds a plan and touches nothing
        # - so retrying it retried an operation that cannot fail, while the
        # actual network I/O happened at `lf.collect_schema()` further down,
        # outside the retry.
        #
        # Measured before the fix, against a nonexistent S3 bucket:
        #
        #   max_attempts=1  ->  2.08s
        #   max_attempts=4  ->  1.60s      (identical; no retries occurred)
        #
        # `--retry-attempts` therefore did nothing for exactly the case the
        # parameter documents itself as being for ("mostly for remote sources").
        # Same lazy-versus-eager shape as finding 395, where `scan_iceberg`
        # deferred a missing table past the try/except meant to catch it.
        if cancellation_token:
            cancellation_token.raise_if_cancelled()
        loaded = plugin.load(source)
        loaded.collect_schema()  # force the I/O the retry is supposed to cover
        return loaded

    try:
        # --- Initial Load via Plugin (with Retry) ---
        if retry_policy:
            lf = execute_with_retry(
                _do_load, retry_policy, context_msg=f"Loading source '{source.alias}'"
            )
        else:
            lf = _do_load()

        # --- Apply Data Path (if applicable) ---
        if isinstance(source, FileSource) and source.data_path:
            lf = _apply_data_path(lf, source.data_path)

    except FileNotFoundError:
        raise
    except ConfigError:
        raise
    except DataIngestError:
        raise
    except PolarsError as e:
        alias = source.alias if hasattr(source, "alias") else "unknown"
        path = source.path if hasattr(source, "path") else "unknown"
        raise DataIngestError(f"Polars error processing {path} ('{alias}'): {e}") from e
    except Exception as e:
        alias = source.alias if hasattr(source, "alias") else "unknown"
        path = source.path if hasattr(source, "path") else "unknown"
        raise DataIngestError(
            f"Unexpected error loading {path} ('{alias}'): {e}"
        ) from e

    if lf is None:
        raise DataIngestError(
            f"Internal error: LazyFrame is None after initial load for '{source.alias}'."
        )

    original_schema = lf.collect_schema()

    # Cache schema for supported files (FileSource only)
    if isinstance(source, FileSource):
        fs = source
        file_suffix = _get_extension(fs.path)
        is_remote = _is_remote_path(fs.path)
        if file_suffix in [".csv", ".jsonl", ".ndjson"] and not is_remote:
            SCHEMA_CACHE.save(fs.path, original_schema)

    # --- Column Name Validation ---
    _validate_column_names(list(original_schema.names()), source.alias)

    # --- Column Selection ---
    if source.cols != "All":
        if source.cols == "None":
            return pl.LazyFrame()  # Empty frame
        cols_to_select = source.cols if isinstance(source.cols, list) else []
        if not cols_to_select:
            logger.warning(
                "No columns specified for selection in alias '%s'. Selecting all.",
                source.alias,
            )
        else:
            valid_cols = [c for c in cols_to_select if c in original_schema]
            if len(valid_cols) < len(cols_to_select):
                # `cols` is an explicit request, and quietly honouring part of
                # it is the failure this tool exists to catch. A column renamed
                # upstream used to produce a WARNING and a green run:
                #
                #   WARNING Alias 'main': Specified columns not found:
                #     {'revenue'}. Selecting available: ['id', 'amount']
                #   columns actually checked: ['amount', 'id']
                #   exit code: 0 | passed: True
                #
                # so the very drift quivra is pointed at was the drift that
                # silenced it. `validate_config` was silent about it too.
                # `degradation.continue_on_error` remains the way to tolerate
                # partial failures deliberately.
                missing = [c for c in cols_to_select if c not in original_schema]
                available = list(original_schema.names())
                suggestions = []
                for name in missing:
                    close = difflib.get_close_matches(name, available, n=1, cutoff=0.6)
                    suggestions.append(
                        f"'{name}' (did you mean '{close[0]}'?)"
                        if close
                        else f"'{name}'"
                    )
                raise DataIngestError(
                    f"Alias '{source.alias}': requested column(s) not present in "
                    f"{getattr(source, 'path', 'the source')}: "
                    f"{', '.join(suggestions)}. Available: {', '.join(available)}"
                )
            lf = lf.select(valid_cols)

    # --- Column Renaming ---
    if source.rename:
        lf = lf.rename(source.rename)

    # --- FileSource Specific Processing ---
    if isinstance(source, FileSource):
        fs = source
        # --- JSON Column Normalization ---
        if fs.json_columns_to_normalize:
            logger.debug(
                "Alias '%s': Normalizing JSON columns: %s",
                fs.alias,
                fs.json_columns_to_normalize,
            )

            current_schema_after_select_rename = lf.collect_schema()
            potential_keys = list(current_schema_after_select_rename.keys())
            if not potential_keys:
                raise DataIngestError(
                    f"Cannot normalize JSON in alias '{fs.alias}': DataFrame has no columns."
                )

            # Determine join key
            join_key_col = potential_keys[0]
            for key_candidate in ["id", "record_id", "key"]:
                if key_candidate in potential_keys:
                    join_key_col = key_candidate
                    break

            original_cols_to_drop_after_norm: list[str] = []
            cols_for_parsing_selection: list[str] = [join_key_col]
            for col_name_to_norm in fs.json_columns_to_normalize:
                if col_name_to_norm in current_schema_after_select_rename:
                    if (
                        current_schema_after_select_rename[col_name_to_norm]
                        == pl.String
                    ):
                        cols_for_parsing_selection.append(col_name_to_norm)
                        original_cols_to_drop_after_norm.append(col_name_to_norm)
                    else:
                        logger.warning(
                            "  Column '%s' for JSON normalization is not String type. Skipping.",
                            col_name_to_norm,
                        )
                else:
                    logger.warning(
                        "  Column '%s' for JSON normalization not found. Skipping.",
                        col_name_to_norm,
                    )

            if original_cols_to_drop_after_norm:
                try:
                    df_to_parse = lf.select(cols_for_parsing_selection).collect()
                    # Optimize memory layout after collection
                    df_to_parse = df_to_parse.rechunk()
                    all_normalized_data = []
                    all_join_keys = []
                    all_discovered_keys: set[str] = set()

                    for record in df_to_parse.iter_rows(named=True):
                        join_key_value = record[join_key_col]
                        parsed_dict = None
                        for json_col_name in original_cols_to_drop_after_norm:
                            json_string = record.get(json_col_name)
                            parsed_dict = _safe_json_loads(json_string)
                            if parsed_dict:
                                break
                        if parsed_dict:
                            all_normalized_data.append(parsed_dict)
                            all_join_keys.append(join_key_value)
                            all_discovered_keys.update(parsed_dict.keys())

                    if not all_normalized_data:
                        logger.warning(
                            "  No valid JSON objects found in columns %s after parsing.",
                            original_cols_to_drop_after_norm,
                        )
                        lf = lf.drop(original_cols_to_drop_after_norm)
                    else:
                        schema_for_norm = {
                            key: pl.Unknown for key in all_discovered_keys
                        }
                        normalized_df_eager = pl.DataFrame(
                            all_normalized_data,
                            schema=schema_for_norm,
                        )
                        keys_df = pl.DataFrame({join_key_col: all_join_keys})
                        # `horizontal_extend` names the unequal-height behavior
                        # that Polars historically supplied for `horizontal`.
                        normalized_df_with_key = pl.concat(
                            [keys_df, normalized_df_eager], how="horizontal_extend"
                        )
                        lf = lf.drop(original_cols_to_drop_after_norm)
                        lf = lf.join(
                            normalized_df_with_key.lazy(), on=join_key_col, how="left"
                        )

                except Exception as e:
                    logger.error(
                        "Error during JSON normalization for alias '%s': %s",
                        fs.alias,
                        e,
                        exc_info=True,
                    )
                    if original_cols_to_drop_after_norm:
                        try:
                            lf = lf.drop(original_cols_to_drop_after_norm)
                        except Exception as drop_e:
                            logger.error(
                                "Failed to drop columns after normalization error: %s",
                                drop_e,
                            )

        # --- Row Filtering ---
        # Note: 'row_query' is aliased to 'row_filter' in the model
        if fs.row_filter:
            lf = lf.filter(pl.sql_expr(fs.row_filter))

    # --- Sampling ---
    # Global config overrides source config? Or vice versa?
    # Usually specific overrides general.
    active_sampling = source.sampling or sampling_config
    if active_sampling and active_sampling.enabled:
        sampler = DataSampler(active_sampling)
        lf = sampler.sample(lf)

    # --- Final Checks ---
    if lf is None:
        raise DataIngestError(
            "LazyFrame became None unexpectedly at end of processing."
        )
    final_schema = lf.collect_schema()
    if (
        not final_schema
        and cast(Any, source.cols) != "None"
        and (isinstance(source.cols, list) and source.cols)
    ):
        logger.warning(
            "Alias '%s': Resulted in empty schema (cols spec: %s).",
            source.alias,
            source.cols,
        )

    logger.debug(
        "Alias '%s': Loaded successfully. Schema: %s", source.alias, final_schema
    )
    return lf
