"""Dataset loading and join-DAG execution."""

import functools
from concurrent.futures import Executor

import polars as pl
from polars.exceptions import PolarsError

from .config import (
    DatabaseSource,
    DataSourceDefinition,
    DegradationPolicy,
    FileSource,
    JoinRule,
)
from .errors import ConfigError, DataJoinError
from .ingest import load_source
from .log import logger
from .resilience import ResilientExecutor
from .retry import RetryPolicy
from .sampling import SamplingConfig

Source = FileSource | DatabaseSource


def _split_join_key(alias_dot_col: str, key_role: str) -> tuple[str, str]:
    """Split and validate an ``alias.column`` join key."""
    try:
        alias, column = alias_dot_col.split(".", 1)
        if not alias or not column:
            raise ValueError("Alias and column must be non-empty.")
    except ValueError as exc:
        raise ConfigError(
            f"{key_role} join key '{alias_dot_col}' invalid: must be "
            f"'alias.column' with non-empty parts. Error: {exc}"
        ) from exc
    return alias, column


def _load_one_with_alias(
    source: Source,
    *,
    retry_policy: RetryPolicy | None,
    sampling_config: SamplingConfig | None,
) -> tuple[str, pl.LazyFrame]:
    """Load one source and keep its alias.

    Module level, not nested inside `_load_frames`, because under `--parallel`
    this is submitted to a ProcessPoolExecutor and a closure cannot be pickled:
    a dataset with two or more files died with "Can't get local object
    '_load_frames.<locals>.load_with_alias'" and exit 5, while the same config
    ran fine serially. The executor is only passed when `len(dataset.files) > 1`,
    so the crash needed a multi-file dataset -- a join -- to appear at all.
    """
    frame = load_source(
        source,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
    )
    return source.alias, frame


def _load_frames(
    dataset: DataSourceDefinition,
    resilience: ResilientExecutor,
    *,
    executor: Executor | None,
    retry_policy: RetryPolicy | None,
    sampling_config: SamplingConfig | None,
) -> dict[str, pl.LazyFrame]:
    """Load every available source and retain its declared alias."""

    load_with_alias = functools.partial(
        _load_one_with_alias,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
    )

    try:
        results = resilience.map(
            load_with_alias,
            dataset.files,
            executor=executor if len(dataset.files) > 1 else None,
            task_name_fn=lambda source: f"Load source '{source.alias}'",
        )
        frames: dict[str, pl.LazyFrame] = {}
        for alias, frame in results:
            if alias in frames:
                raise ConfigError(
                    f"Dataset '{dataset.name}': duplicate file alias '{alias}'. "
                    "Aliases must be unique - the later source would silently "
                    "replace the earlier one (and which one survives is "
                    "nondeterministic when sources load in parallel)."
                )
            frames[alias] = frame
        return frames
    except Exception:
        # The error itself is deliberately not repeated. This re-raises
        # unconditionally, so whoever catches it reports the failure -- and
        # with three layers each logging the same exception on its way up, one
        # missing file was stated four times on stderr. What this layer knows
        # and the others do not is *which dataset* was being built, so that is
        # all it adds.
        logger.error(
            "Dataset '%s' build aborted due to source load failures.", dataset.name
        )
        raise


def _base_frame(
    dataset: DataSourceDefinition,
    frames: dict[str, pl.LazyFrame],
    policy: DegradationPolicy,
) -> tuple[str, pl.LazyFrame]:
    """Resolve the required first source in the declared join chain."""
    if not frames:
        message = f"Dataset '{dataset.name}': All sources failed to load."
        logger.error(message)
        raise DataJoinError(message)

    alias = dataset.files[0].alias
    if alias not in frames:
        message = (
            f"Dataset '{dataset.name}': Primary source '{alias}' failed to load. "
            "Cannot build dataset."
        )
        if policy.continue_on_error:
            logger.error(
                "%s (Policy allows continuation, but dataset is effectively broken).",
                message,
            )
        raise DataJoinError(message)
    return alias, frames[alias]


def _missing_right_dependency(
    dataset: DataSourceDefinition,
    alias: str,
    join_label: str,
    frames: dict[str, pl.LazyFrame],
    policy: DegradationPolicy,
) -> bool:
    """Return whether a known failed dependency may be skipped."""
    if alias in frames:
        return False
    if alias not in {source.alias for source in dataset.files}:
        raise ConfigError(
            f"Dataset '{dataset.name}', {join_label}: right alias '{alias}' is "
            "not defined in this dataset's files. "
            f"Known aliases: {sorted(frames)}."
        )
    message = (
        f"Dataset '{dataset.name}': Join skipped - right dependency "
        f"'{alias}' failed to load."
    )
    if not policy.continue_on_error:
        raise DataJoinError(message)
    logger.warning(message)
    return True


def _require_join_columns(
    dataset: DataSourceDefinition,
    join_label: str,
    left_alias: str,
    left_column: str,
    right_alias: str,
    right_column: str,
    frames: dict[str, pl.LazyFrame],
) -> tuple[pl.LazyFrame, pl.LazyFrame]:
    """Resolve join frames and fail before Polars on missing aliases/columns."""
    if left_alias not in frames:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Left alias '{left_alias}' "
            f"not found in loaded frames. Available: {list(frames)}"
        )
    if right_alias not in frames:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Right alias '{right_alias}' "
            f"not found in loaded frames. Available: {list(frames)}"
        )

    left, right = frames[left_alias], frames[right_alias]
    left_schema, right_schema = left.collect_schema(), right.collect_schema()
    if left_column not in left_schema:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Left join column "
            f"'{left_column}' not found in alias '{left_alias}'. Available "
            f"columns: {list(left_schema)}"
        )
    if right_column not in right_schema:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Right join column "
            f"'{right_column}' not found in alias '{right_alias}'. Available "
            f"columns: {list(right_schema)}"
        )
    return left, right


def _execute_join(
    dataset: DataSourceDefinition,
    rule: JoinRule,
    join_label: str,
    left_alias: str,
    left_column: str,
    right_alias: str,
    right_column: str,
    frames: dict[str, pl.LazyFrame],
) -> pl.LazyFrame:
    """Validate and execute one configured join."""
    left, right = _require_join_columns(
        dataset,
        join_label,
        left_alias,
        left_column,
        right_alias,
        right_column,
        frames,
    )
    suffix = f"_{right_alias}"
    logger.debug(
        "Performing join: %s.%s WITH %s.%s (how: %s, suffix: '%s')",
        left_alias,
        left_column,
        right_alias,
        right_column,
        rule.how,
        suffix,
    )
    try:
        if rule.how == "cross":
            logger.warning(
                "Dataset '%s', %s: 'cross' join ignores the configured join "
                "keys (%s.%s / %s.%s) - a cross join is the cartesian product "
                "of both frames.",
                dataset.name,
                join_label,
                left_alias,
                left_column,
                right_alias,
                right_column,
            )
            return left.join(right, how="cross", suffix=suffix)
        return left.join(
            right,
            left_on=left_column,
            right_on=right_column,
            how=rule.polars_how,
            suffix=suffix,
        )
    except PolarsError as exc:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Polars join operation "
            f"failed. Error: {exc}"
        ) from exc
    except Exception as exc:
        raise DataJoinError(
            f"Dataset '{dataset.name}', {join_label}: Unexpected error during "
            f"join. Error: {exc}"
        ) from exc


def build_dataset(
    ds: DataSourceDefinition,
    executor: Executor | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    degradation_policy: DegradationPolicy | None = None,
) -> pl.LazyFrame:
    """Load sources and execute the dataset's declared join chain."""
    logger.info("Building dataset: '%s'", ds.name)
    if not ds.files:
        raise DataJoinError(
            f"Dataset '{ds.name}' has no sources defined and cannot be built."
        )

    policy = degradation_policy or DegradationPolicy(continue_on_error=False)
    frames = _load_frames(
        ds,
        ResilientExecutor(policy),
        executor=executor,
        retry_policy=retry_policy,
        sampling_config=sampling_config,
    )
    current_alias, current = _base_frame(ds, frames, policy)
    logger.debug(
        "Dataset '%s': Initial base frame from alias '%s', schema: %s",
        ds.name,
        current_alias,
        current.collect_schema(),
    )

    for rule in ds.join:
        left_alias, left_column = _split_join_key(rule.left, "Left")
        right_alias, right_column = _split_join_key(rule.right, "Right")
        label = f"Join {left_alias}.{left_column} <-> {right_alias}.{right_column}"
        if _missing_right_dependency(ds, right_alias, label, frames, policy):
            continue
        current = _execute_join(
            ds,
            rule,
            label,
            left_alias,
            left_column,
            right_alias,
            right_column,
            frames,
        )
        frames[left_alias] = current
        if right_alias != left_alias:
            frames[right_alias] = current
        current_alias = left_alias
        logger.debug(
            "Dataset '%s': Join successful. Evolved frame ('%s') schema: %s",
            ds.name,
            current_alias,
            current.collect_schema(),
        )

    final_schema = current.collect_schema()
    logger.info(
        "Dataset '%s' built successfully. Final schema (%d cols): %s",
        ds.name,
        len(final_schema),
        final_schema,
    )
    return current
