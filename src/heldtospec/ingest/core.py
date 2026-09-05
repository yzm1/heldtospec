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
from .cache import (
    SCHEMA_CACHE,
    SCHEMA_CACHED_EXTENSIONS,
    clear_file_cache,
    is_caching_disabled,
)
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


def _where_it_looked(file_path: pathlib.Path) -> str:
    """Explain where a path was searched, and why it might be the wrong place.

    A missing file has two common causes that the path alone cannot separate: a
    typo, and running from the wrong directory. A relative path resolves
    against the *working directory*, not against the config file that contains
    it -- which is why every orchestration example under `examples/` runs only
    from its own directory.
    """
    lines = []
    resolved = file_path.resolve()
    if str(resolved) != str(file_path):
        # Only when resolution changes the path. For a plain absolute path the
        # two are identical and the line repeats itself; for a relative one, or
        # an absolute one carrying `..` or a symlink, it is the whole answer.
        lines.append(f"Looked in: {resolved}")
    if not file_path.is_absolute():
        lines.append(
            f"Relative paths resolve against the working directory "
            f"({pathlib.Path.cwd()}), not the config file."
        )
    similar = _suggest_similar_files(file_path)
    if similar:
        lines.append("Did you mean one of these?\n  " + "\n  ".join(similar))
    return "\n".join(lines)


def _validate_file_source_path(source: FileSource) -> None:
    """Validate a local file path before asking a loader to handle it."""
    logger.info("Loading file (alias: '%s') from path: '%s'", source.alias, source.path)
    is_remote = _is_remote_path(source.path)
    is_glob = _is_glob_pattern(source.path)
    file_path = pathlib.Path(source.path)

    if not is_remote and not is_glob:
        if not file_path.exists():
            # The message says what happened, on one line. Everything that
            # explains how to fix it goes to `guidance`, which the CLI shows
            # once in the error panel.
            #
            # It used to be appended to the message, and an error propagating
            # through the loader, the dataset builder and the top-level handler
            # is logged by each of them -- so one missing file produced 28 lines
            # of stderr stating the same three-line cause four times.
            raise FileNotFoundError_(
                f"File not found: {file_path} (alias: '{source.alias}')",
                guidance=_where_it_looked(file_path),
            )
        extension = _get_extension(source.path)
        table_directory = file_path.is_dir() and extension in {
            ".delta",
            ".iceberg",
        }
        if not file_path.is_file() and not table_directory:
            raise FileNotFoundError_(
                f"Path is not a file: {file_path} (alias: '{source.alias}')"
            )
    elif is_glob and not is_remote:
        logger.debug(
            "Path '%s' contains glob wildcards; skipping direct file existence check.",
            source.path,
        )


def _load_initial_frame(
    source: FileSource | DatabaseSource,
    plugin: Any,
    cancellation_token: CancellationToken | None,
    retry_policy: RetryPolicy | None,
) -> pl.LazyFrame:
    """Load a source through its plugin and force deferred I/O inside retries."""

    def load_and_resolve_schema() -> pl.LazyFrame:
        # A remote LazyFrame can defer all I/O until schema resolution. Keeping
        # that operation in the retried body makes retry policy meaningful.
        if cancellation_token:
            cancellation_token.raise_if_cancelled()
        loaded = cast(pl.LazyFrame, plugin.load(source))
        loaded.collect_schema()
        return loaded

    try:
        if retry_policy:
            frame = execute_with_retry(
                load_and_resolve_schema,
                retry_policy,
                context_msg=f"Loading source '{source.alias}'",
            )
        else:
            frame = load_and_resolve_schema()

        if isinstance(source, FileSource) and source.data_path:
            frame = _apply_data_path(frame, source.data_path)
        return frame
    except (FileNotFoundError, ConfigError, DataIngestError):
        raise
    except PolarsError as error:
        path = getattr(source, "path", "unknown")
        raise DataIngestError(
            f"Polars error processing {path} ('{source.alias}'): {error}"
        ) from error
    except Exception as error:
        path = getattr(source, "path", "unknown")
        raise DataIngestError(
            f"Unexpected error loading {path} ('{source.alias}'): {error}"
        ) from error


def _select_requested_columns(
    frame: pl.LazyFrame,
    source: FileSource | DatabaseSource,
    original_schema: pl.Schema,
) -> pl.LazyFrame:
    """Apply an explicit column selection, rejecting silently missing names."""
    if source.cols == "All":
        return frame
    if source.cols == "None":
        return pl.LazyFrame()

    requested = source.cols if isinstance(source.cols, list) else []
    if not requested:
        logger.warning(
            "No columns specified for selection in alias '%s'. Selecting all.",
            source.alias,
        )
        return frame

    valid = [column for column in requested if column in original_schema]
    if len(valid) == len(requested):
        return frame.select(valid)

    missing = [column for column in requested if column not in original_schema]
    available = list(original_schema.names())
    suggestions = []
    for name in missing:
        close = difflib.get_close_matches(name, available, n=1, cutoff=0.6)
        suggestions.append(
            f"'{name}' (did you mean '{close[0]}'?)" if close else f"'{name}'"
        )
    raise DataIngestError(
        f"Alias '{source.alias}': requested column(s) not present in "
        f"{getattr(source, 'path', 'the source')}: {', '.join(suggestions)}. "
        f"Available: {', '.join(available)}"
    )


def _normalize_json_columns(frame: pl.LazyFrame, source: FileSource) -> pl.LazyFrame:
    """Expand the first valid configured JSON object and join it by row key."""
    columns = source.json_columns_to_normalize
    if not columns:
        return frame

    logger.debug("Alias '%s': Normalizing JSON columns: %s", source.alias, columns)
    current_schema = frame.collect_schema()
    potential_keys = list(current_schema.keys())
    if not potential_keys:
        raise DataIngestError(
            f"Cannot normalize JSON in alias '{source.alias}': DataFrame has no columns."
        )

    join_key = next(
        (name for name in ("id", "record_id", "key") if name in potential_keys),
        potential_keys[0],
    )
    columns_to_drop: list[str] = []
    parsing_columns = [join_key]
    for column in columns:
        if column not in current_schema:
            logger.warning(
                "  Column '%s' for JSON normalization not found. Skipping.", column
            )
        elif current_schema[column] != pl.String:
            logger.warning(
                "  Column '%s' for JSON normalization is not String type. Skipping.",
                column,
            )
        else:
            parsing_columns.append(column)
            columns_to_drop.append(column)

    if not columns_to_drop:
        return frame

    try:
        records = frame.select(parsing_columns).collect().rechunk()
        normalized_data = []
        join_keys = []
        discovered_keys: set[str] = set()
        for record in records.iter_rows(named=True):
            parsed = next(
                (
                    value
                    for column in columns_to_drop
                    if (value := _safe_json_loads(record.get(column)))
                ),
                None,
            )
            if parsed:
                normalized_data.append(parsed)
                join_keys.append(record[join_key])
                discovered_keys.update(parsed.keys())

        if not normalized_data:
            logger.warning(
                "  No valid JSON objects found in columns %s after parsing.",
                columns_to_drop,
            )
            return frame.drop(columns_to_drop)

        normalized = pl.DataFrame(
            normalized_data,
            schema={key: pl.Unknown for key in discovered_keys},
        )
        keys = pl.DataFrame({join_key: join_keys})
        normalized_with_key = pl.concat([keys, normalized], how="horizontal_extend")
        return frame.drop(columns_to_drop).join(
            normalized_with_key.lazy(), on=join_key, how="left"
        )
    except Exception as error:
        logger.error(
            "Error during JSON normalization for alias '%s': %s",
            source.alias,
            error,
            exc_info=True,
        )
        try:
            return frame.drop(columns_to_drop)
        except Exception as drop_error:
            logger.error(
                "Failed to drop columns after normalization error: %s", drop_error
            )
            return frame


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
    # `--no-cache` used to set HELDTOSPEC_FILE_CACHE_SIZE=0 from cli/main.py, long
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

    if isinstance(source, FileSource):
        _validate_file_source_path(source)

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

    lf = _load_initial_frame(source, plugin, cancellation_token, retry_policy)

    original_schema = lf.collect_schema()

    # Cache schema for supported files (FileSource only)
    if isinstance(source, FileSource):
        fs = source
        file_suffix = _get_extension(fs.path)
        is_remote = _is_remote_path(fs.path)
        if file_suffix in SCHEMA_CACHED_EXTENSIONS and not is_remote:
            SCHEMA_CACHE.save(fs.path, original_schema)

    # --- Column Name Validation ---
    _validate_column_names(list(original_schema.names()), source.alias)

    lf = _select_requested_columns(lf, source, original_schema)

    # --- Column Renaming ---
    if source.rename:
        # Renaming a column the file does not have used to reach the CLI's
        # top-level handler, which reports "Unexpected critical error" and
        # prints a traceback - exit 5, telling CI that HeldToSpec broke when the
        # config was wrong. Polars says only `"no_such_col" not found`; the
        # alias, the path and the available columns are what make that
        # actionable, exactly as the `cols:` check a few lines above does.
        missing = [name for name in source.rename if name not in original_schema]
        if missing:
            available = ", ".join(original_schema.names())
            suggestions = []
            for name in missing:
                close = difflib.get_close_matches(
                    name, available.split(", "), n=1, cutoff=0.6
                )
                suggestions.append(
                    f"'{name}' (did you mean '{close[0]}'?)" if close else f"'{name}'"
                )
            raise DataIngestError(
                f"Alias '{source.alias}': cannot rename column(s) not present in "
                f"{getattr(source, 'path', 'the source')}: {', '.join(suggestions)}. "
                f"Available: {available}"
            )
        lf = lf.rename(source.rename)

    # --- FileSource Specific Processing ---
    if isinstance(source, FileSource):
        fs = source
        lf = _normalize_json_columns(lf, fs)

        # --- Row Filtering ---
        # Note: 'row_query' is aliased to 'row_filter' in the model
        if fs.row_filter:
            # `pl.sql_expr` raises a bare parse error that names neither the
            # alias nor the setting it came from, and it reached the same
            # "Unexpected critical error" path.
            try:
                filter_expr = pl.sql_expr(fs.row_filter)
            except Exception as exc:
                raise DataIngestError(
                    f"Alias '{fs.alias}': row_filter {fs.row_filter!r} is not a "
                    f"valid SQL expression ({exc})"
                ) from exc
            lf = lf.filter(filter_expr)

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
    # This cannot currently fire, and the reason is worth writing down because
    # it is not obvious: `_select_requested_columns` returns an empty frame for
    # exactly one input, `cols: "None"`, and the second clause below excludes
    # that. Every other route either returns the frame unchanged, selects a
    # non-empty subset, or raises `DataIngestError` naming the missing columns.
    # So the guard is defensive against a shape the selection cannot produce.
    # Left in place rather than removed: it costs a schema read that already
    # happened, and it is the right warning if a future loader can return an
    # empty frame for a non-empty `cols`.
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


def warn_if_empty_slice_is_actually_unreadable(frame: pl.LazyFrame, task: str) -> None:
    """Report a file that only *looks* empty to a row count.

    The evaluator decides a slice is empty with `select(pl.len())`, a fast
    path that never parses fields. For a CSV whose last record has an
    unterminated quote, Polars returns 0 from that count -- and from
    `limit(1)`, which also skips parsing -- while a real collect raises. A
    truncated upload therefore reached "produced no metric records" and
    exited 4 with the same message a valid zero-row table produces.

    Called only when the slice already counted as empty, so the collect is
    cheap. This reports the cause and returns: failing closed is the
    evaluator's existing contract and is not changed here.
    """
    try:
        frame.collect()
    except Exception as exc:
        logger.error(
            "AnalysisTask '%s': the data counted as zero rows, but reading it "
            "fails, which is what a malformed file looks like to a row count: "
            "%s",
            task,
            exc,
        )
