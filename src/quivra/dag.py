# --- src/quivra/dag.py ---


from concurrent.futures import Executor

import polars as pl
from polars.exceptions import PolarsError

from .config import (
    DatabaseSource,
    DataSourceDefinition,  # Import FileSpec for type hint if needed elsewhere
    DegradationPolicy,
    FileSource,
)
from .errors import ConfigError, DataJoinError
from .ingest import load_source
from .log import logger
from .resilience import ResilientExecutor
from .retry import RetryPolicy
from .sampling import SamplingConfig


def _split_join_key(alias_dot_col: str, key_role: str) -> tuple[str, str]:
    """Splits 'alias.column' string and validates format."""
    try:
        alias, col = alias_dot_col.split(".", 1)
        if not alias or not col:  # Ensure both parts are non-empty
            raise ValueError("Alias and column must be non-empty.")
    except ValueError as exc:
        # This is a configuration error if the format is wrong
        raise ConfigError(
            f"{key_role} join key '{alias_dot_col}' invalid: must be 'alias.column' with non-empty parts. Error: {exc}"
        ) from exc
    return alias, col


def build_dataset(
    ds: DataSourceDefinition,
    executor: Executor | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    degradation_policy: DegradationPolicy | None = None,
) -> pl.LazyFrame:
    """Loads sources and executes joins defined in a Dataset configuration."""
    logger.info(f"Building dataset: '{ds.name}'")
    if not ds.files:
        logger.warning(
            f"Dataset '{ds.name}' has no sources defined. Returning empty LazyFrame."
        )
        return pl.LazyFrame()  # Return empty LazyFrame (no schema)

    # --- Setup Resilience ---
    policy = degradation_policy or DegradationPolicy(continue_on_error=False)
    res_exec = ResilientExecutor(policy)

    # --- Load all sources first ---
    frames: dict[str, pl.LazyFrame] = {}

    def _load_task(source: FileSource | DatabaseSource) -> pl.LazyFrame:
        return load_source(
            source,
            retry_policy=retry_policy,
            sampling_config=sampling_config,
        )

    # Provide a task name function for logging
    def _task_name(source: FileSource | DatabaseSource) -> str:
        return f"Load source '{source.alias}'"

    # Execute loading using ResilientExecutor (handles parallel/sequential + errors)
    # map returns generator, consume it to populate frames
    # Note: map yields results of *successes* only
    # But we need to map result to alias. map yields R.
    # We can wrap _load_task to return (alias, lf)

    def _load_with_alias(
        source: FileSource | DatabaseSource,
    ) -> tuple[str, pl.LazyFrame]:
        return source.alias, _load_task(source)

    try:
        # We process ALL files
        results = res_exec.map(
            _load_with_alias,
            ds.files,
            executor=executor if len(ds.files) > 1 else None,
            task_name_fn=_task_name,
        )

        for alias, lf in results:
            if alias in frames:
                raise ConfigError(
                    f"Dataset '{ds.name}': duplicate file alias '{alias}'. "
                    "Aliases must be unique - the later source would silently "
                    "replace the earlier one (and which one survives is "
                    "nondeterministic when sources load in parallel)."
                )
            frames[alias] = lf

    except Exception as e:
        # If strict policy or max failures reached, ResilientExecutor raises.
        # We catch and re-raise to stop dataset build.
        logger.error(
            f"Dataset '{ds.name}' build aborted due to source load failures: {e}"
        )
        raise

    # Check if we have enough data to proceed
    if not frames:
        msg = f"Dataset '{ds.name}': All sources failed to load."
        logger.error(msg)
        if policy.continue_on_error:
            return pl.LazyFrame()
        raise DataJoinError(msg)

    # --- Perform joins sequentially ---
    # Start with the frame corresponding to the first file listed
    # If the first file failed, we must try to find the next valid "base"?
    # Joins are typically defined relative to aliases.
    # If 'files[0]' (base) is missing, but 'files[1]' exists, we can't just swap them
    # unless 'files[1]' is the left side of a join.
    # But typically the DAG starts with files[0].

    base_source_alias = ds.files[0].alias

    if base_source_alias not in frames:
        # If the primary base is missing, we can't easily proceed with the defined join sequence
        # unless we skip joins that depend on it.
        # But wait, joins are left-associative usually starting from base.
        # If base is gone, the whole chain is broken.
        msg = f"Dataset '{ds.name}': Primary source '{base_source_alias}' failed to load. Cannot build dataset."
        if policy.continue_on_error:
            logger.error(
                msg
                + " (Policy allows continuation, but dataset is effectively broken)."
            )
            # Return empty or raise?
            # If we return empty, tasks depending on it will skip.
            return pl.LazyFrame()
        else:
            raise DataJoinError(msg)

    current_frame_alias = base_source_alias
    current_lf = frames[current_frame_alias]
    logger.debug(
        f"Dataset '{ds.name}': Initial base frame from alias '{current_frame_alias}', schema: {current_lf.collect_schema()}"
    )  # Use collect_schema

    for _i, jr in enumerate(ds.join):
        # Check if sources exist
        # jr.left might be an alias or the accumulated result?
        # Our join config assumes 'left' is an alias or it refers to the ongoing stream?
        # Looking at implementation: `_split_join_key` gets alias.
        # BUT the logic is: `current_lf.join(frames[r_alias]...)`
        # It assumes `current_lf` corresponds to `l_alias` or contains `l_col`.
        # Actually, the logic below (lines 80+) joins `current_lf` with `frames[r_alias]`.
        # It verifies `l_alias` matches `current_frame_alias` OR previous joins?
        # Let's inspect the existing logic.

        l_alias, l_col = _split_join_key(jr.left, "Left")
        r_alias, r_col = _split_join_key(jr.right, "Right")
        join_label = f"Join {l_alias}.{l_col} <-> {r_alias}.{r_col}"

        # Verify right side availability.
        if r_alias not in frames:
            known = sorted(frames)
            if r_alias not in {f.alias for f in ds.files}:
                # The alias is not defined anywhere - a config typo, not a load
                # failure. Always an error: silently skipping the join means the
                # user's configured join never ran and the run still "passed".
                raise ConfigError(
                    f"Dataset '{ds.name}', {join_label}: right alias "
                    f"'{r_alias}' is not defined in this dataset's files. "
                    f"Known aliases: {known}."
                )
            msg = (
                f"Dataset '{ds.name}': Join skipped - right dependency "
                f"'{r_alias}' failed to load."
            )
            if not policy.continue_on_error:
                raise DataJoinError(msg)
            logger.warning(msg)
            continue

        # Verify left side (must be in the accumulated state)
        # Note: current logic validation might need `l_alias` to be one of the *previously joined* aliases.
        # But we just check if we can join.

        # ... logic continues ...

        # Check if aliases involved in the join exist (should always pass if file loading succeeded)
        if l_alias not in frames:
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Left alias '{l_alias}' not found in loaded frames. Available: {list(frames.keys())}"
            )
        if r_alias not in frames:
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Right alias '{r_alias}' not found in loaded frames. Available: {list(frames.keys())}"
            )

        left_df_to_join = frames[l_alias]
        right_df_to_join = frames[r_alias]

        # Check if join columns exist in the respective frames *before* attempting the join
        left_schema = left_df_to_join.collect_schema()
        right_schema = right_df_to_join.collect_schema()
        if l_col not in left_schema:
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Left join column '{l_col}' not found in alias '{l_alias}'. Available columns: {list(left_schema.keys())}"
            )
        if r_col not in right_schema:
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Right join column '{r_col}' not found in alias '{r_alias}'. Available columns: {list(right_schema.keys())}"
            )

        try:
            # Add suffix for columns from the right frame to prevent name collisions
            join_suffix = f"_{r_alias}"
            logger.debug(
                f"Performing join: {l_alias}.{l_col} WITH {r_alias}.{r_col} (how: {jr.how}, suffix: '{join_suffix}')"
            )
            # Perform the actual join.
            # A cross join is the cartesian product and takes no keys - Polars
            # raises "cross join should not pass join keys" if any are given.
            # `how: cross` is permitted by the config schema, so it must work:
            # the keys are required by JoinRule but meaningless here, so they
            # are ignored (with a warning) rather than passed through.
            if jr.how == "cross":
                logger.warning(
                    "Dataset '%s', %s: 'cross' join ignores the configured join "
                    "keys (%s.%s / %s.%s) - a cross join is the cartesian "
                    "product of both frames.",
                    ds.name,
                    join_label,
                    l_alias,
                    l_col,
                    r_alias,
                    r_col,
                )
                current_lf = left_df_to_join.join(
                    right_df_to_join, how="cross", suffix=join_suffix
                )
            else:
                current_lf = left_df_to_join.join(
                    right_df_to_join,
                    left_on=l_col,
                    right_on=r_col,
                    # `outer` is the config spelling; Polars renamed it to
                    # `full` in 0.20.29 and warns on every use of the old name.
                    how=jr.polars_how,
                    suffix=join_suffix,
                )
            # Update the dictionary: the result of the join now lives under the left alias
            frames[l_alias] = current_lf
            # Every join result is also reachable under the right alias, so a
            # subsequent join keyed on *either* side continues to build on the
            # accumulated frame. Without this, joins that don't share a left
            # alias silently discarded the earlier result - `a<->b` then
            # `c<->b` returned only `c⋈b`, dropping a's columns with no
            # warning, and metrics then ran against a different shape than the
            # config described.
            if r_alias != l_alias:
                frames[r_alias] = current_lf
            current_frame_alias = (
                l_alias  # Track the alias holding the main evolving frame
            )

        except PolarsError as exc:  # Catch specific Polars errors during join
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Polars join operation failed. Error: {exc}"
            ) from exc
        except Exception as exc:  # Catch any other unexpected error during join
            raise DataJoinError(
                f"Dataset '{ds.name}', {join_label}: Unexpected error during join. Error: {exc}"
            ) from exc

        logger.debug(
            f"Dataset '{ds.name}': Join successful. Evolved frame ('{current_frame_alias}') schema: {current_lf.collect_schema()}"
        )  # Use collect_schema

    final_schema = current_lf.collect_schema()
    logger.info(
        f"Dataset '{ds.name}' built successfully. Final schema ({len(final_schema)} cols): {final_schema}"
    )
    return current_lf
