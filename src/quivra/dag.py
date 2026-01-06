# --- src/quivra/dag.py ---


from concurrent.futures import Executor, as_completed

import polars as pl
from polars.exceptions import PolarsError

from .config import (
    DataSourceDefinition,  # Import FileSpec for type hint if needed elsewhere
)
from .errors import ConfigError, DataJoinError
from .ingest import load_source
from .log import logger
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
) -> pl.LazyFrame:
    """Loads sources and executes joins defined in a Dataset configuration."""
    logger.info(f"Building dataset: '{ds.name}'")
    if not ds.files:
        logger.warning(
            f"Dataset '{ds.name}' has no sources defined. Returning empty LazyFrame."
        )
        return pl.LazyFrame()  # Return empty LazyFrame (no schema)

    # --- Load all sources first ---
    frames: dict[str, pl.LazyFrame] = {}

    if executor and len(ds.files) > 1:
        future_to_alias = {
            executor.submit(
                load_source,
                source,
                retry_policy=retry_policy,
                sampling_config=sampling_config,
            ): source.alias
            for source in ds.files
        }
        for future in as_completed(future_to_alias):
            alias = future_to_alias[future]

            try:
                frames[alias] = future.result()
            except Exception as e:
                logger.error(
                    f"Failed to load source for alias '{alias}' in dataset '{ds.name}'. Halting build. Error: {e}"
                )
                raise
    else:
        for source in ds.files:
            try:
                # load_source handles FileNotFoundError, ConfigError, DataIngestError
                frames[source.alias] = load_source(
                    source,
                    retry_policy=retry_policy,
                    sampling_config=sampling_config,
                )
            except Exception as e:
                # Log and re-raise to halt dataset build if any source fails
                logger.error(
                    f"Failed to load source for alias '{source.alias}' in dataset '{ds.name}'. Halting build. Error: {e}"
                )
                raise

    # --- Perform joins sequentially ---
    # Start with the frame corresponding to the first file listed
    current_frame_alias = ds.files[0].alias
    current_lf = frames[current_frame_alias]
    logger.debug(
        f"Dataset '{ds.name}': Initial base frame from alias '{current_frame_alias}', schema: {current_lf.collect_schema()}"
    )  # Use collect_schema

    for i, jr in enumerate(ds.join):
        join_label = f"Join {i + 1}/{len(ds.join)} ('{jr.left}' {jr.how} '{jr.right}')"
        logger.info(f"Dataset '{ds.name}': Applying {join_label}")

        # Validate join key format
        l_alias, l_col = _split_join_key(jr.left, "Left")
        r_alias, r_col = _split_join_key(jr.right, "Right")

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
            # Perform the actual join
            current_lf = left_df_to_join.join(
                right_df_to_join,
                left_on=l_col,
                right_on=r_col,
                how=jr.how,
                suffix=join_suffix,
            )
            # Update the dictionary: the result of the join now lives under the left alias
            frames[l_alias] = current_lf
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
