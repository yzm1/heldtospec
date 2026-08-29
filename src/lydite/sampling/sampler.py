import logging
import secrets
from typing import overload

import polars as pl

from ..errors import ConfigError
from .models import SamplingConfig, SamplingStrategy

logger = logging.getLogger(__name__)


class DataSampler:
    """Handles data sampling based on configuration."""

    def __init__(self, config: SamplingConfig):
        self.config = config

    @overload
    def sample(self, df: pl.LazyFrame) -> pl.LazyFrame: ...

    @overload
    def sample(self, df: pl.DataFrame) -> pl.DataFrame: ...

    def sample(self, df: pl.LazyFrame | pl.DataFrame) -> pl.LazyFrame | pl.DataFrame:
        """
        Applies the sampling strategy to the DataFrame or LazyFrame.

        Args:
            df: The data container (LazyFrame preferred).

        Returns:
            Sampled LazyFrame or DataFrame.

        Note:
            For LazyFrame inputs, some strategies (random, stratified) *may* trigger efficiency warnings
            or suboptimal execution plans, but we strive to keep it lazy where possible.
        """
        if not self.config.enabled:
            return df

        strategy = self.config.strategy
        size = self.config.size
        seed = self.config.seed

        if strategy == SamplingStrategy.AUTO:
            strategy = (
                SamplingStrategy.STRATIFIED
                if self.config.stratify_col
                else SamplingStrategy.RANDOM
            )
            logger.info("Resolved sampling strategy 'auto' to '%s'", strategy.value)

        logger.info(f"Applying sampling: strategy='{strategy}' size={size} seed={seed}")

        # HEAD strategy
        if strategy == SamplingStrategy.HEAD:
            return df.head(size)

        # TAIL strategy
        if strategy == SamplingStrategy.TAIL:
            return df.tail(size)

        # RANDOM strategy
        if strategy == SamplingStrategy.RANDOM:
            if isinstance(df, pl.LazyFrame):
                # Keep the selection lazy and exact. The former probability
                # filter used a 10% buffer and then `head(size)`, but a buffer
                # cannot guarantee enough matches (20 rows, size=1, seed=1
                # deterministically returned zero rows).
                # 1. Get total count
                try:
                    # Use collect_schema() to check if empty? No, need count.
                    # select(len()) is generally fast even on large files (metadata or quick scan)
                    total_rows = df.select(pl.len()).collect().item()
                except Exception as e:
                    logger.warning(
                        f"Failed to get row count for sampling optimization: {e}. Falling back to eager sample."
                    )
                    return (
                        df.collect()
                        .sample(n=size, seed=seed, with_replacement=False)
                        .lazy()
                    )

                if total_rows <= size:
                    return df

                existing = set(df.collect_schema().names())
                index_col = "_lydite_sample_index"
                hash_col = "_lydite_sample_hash"
                while index_col in existing:
                    index_col += "_"
                while hash_col in existing or hash_col == index_col:
                    hash_col += "_"

                # `seed=None` is the caller asking for a genuinely random
                # sample - `SamplingConfig.seed` defaults to 42, so None is only
                # ever explicit. Substituting 42 here made the lazy path
                # deterministic while the eager path below stayed random, so the
                # same config reproduced or did not depending on whether the
                # source happened to be lazy:
                #
                #   seed=None, lazy  -> 1 distinct result over 3 runs
                #   seed=None, eager -> 3 distinct results over 3 runs
                hash_seed = secrets.randbits(64) if seed is None else seed % (2**64)
                return (
                    df.with_row_index(index_col)
                    .with_columns(
                        pl.col(index_col).hash(seed=hash_seed).alias(hash_col)
                    )
                    .sort([hash_col, index_col])
                    .head(size)
                    .drop([hash_col, index_col])
                )

            # DataFrame (eager)
            return df.sample(n=size, seed=seed, with_replacement=False)

        # STRATIFIED strategy
        if strategy == SamplingStrategy.STRATIFIED:
            return self._sample_stratified(df, size, seed)

        raise ValueError(f"Unsupported sampling strategy: {strategy}")

    def _sample_stratified(
        self,
        df: pl.DataFrame | pl.LazyFrame,
        size: int,
        seed: int | None,
    ) -> pl.DataFrame | pl.LazyFrame:
        """Proportional sampling across the strata of `stratify_col`.

        Extracted from `sample`, which the maintainability gate caps at 180
        lines and which this branch pushed past.
        """
        strat_col = self.config.stratify_col
        if not strat_col:
            # ConfigError, not ValueError. A ValueError reached the CLI's
            # top-level handler, which reports "Unexpected critical error",
            # prints a traceback and exits 5 - the code that says Lydite
            # broke. Asking for stratified sampling without naming a column
            # is a configuration mistake, and exits 1 accordingly.
            #
            # The message names where the setting lives, because there is
            # no `--stratify-col` flag: `--sample-strategy stratified`
            # cannot be satisfied from the command line at all, only from a
            # `sampling:` block.
            raise ConfigError(
                "Stratified sampling requires 'stratify_col'. There is no "
                "command-line flag for it; set it in the config's "
                "`sampling:` block, for example:\n"
                "    sampling:\n"
                "      enabled: true\n"
                "      strategy: stratified\n"
                "      stratify_col: <column>"
            )

        # Exact proportional sampling requires group sizes, so the lazy
        # input is materialized once before allocation.
        #
        # Every other strategy hands back what it was given. This one
        # returned the collected DataFrame, so a lazy caller - which is
        # every caller in the pipeline, since `ingest/core.py` does
        # `lf = sampler.sample(lf)` - got a DataFrame back and the run died
        # with "Internal evaluator error - invalid data provided to metric".
        # Stratified sampling therefore did not work at all, from the CLI or
        # from a config. `was_lazy` restores the caller's own shape.
        was_lazy = isinstance(df, pl.LazyFrame)
        logger.warning("Stratified sampling forces materialization.")
        if isinstance(df, pl.LazyFrame):
            df = df.collect()

        def _restore(frame: pl.DataFrame) -> pl.DataFrame | pl.LazyFrame:
            return frame.lazy() if was_lazy else frame

        if strat_col not in df.columns:
            # ConfigError for the same reason as the missing-column case
            # above: naming a column that is not there is a configuration
            # mistake, not Lydite failing.
            raise ConfigError(
                f"Stratified sampling column '{strat_col}' was not found. "
                f"Available columns: {df.columns}"
            )
        if size >= df.height:
            return _restore(df)
        if size == 0:
            return _restore(df.head(0))

        # Allocate the requested total proportionally using the largest
        # remainder method. This preserves the population distribution,
        # includes null as a real stratum, and always returns exactly
        # `size` rows.
        groups = df.partition_by(strat_col, maintain_order=True)
        exact = [size * group.height / df.height for group in groups]
        quotas = [int(value) for value in exact]
        remainder_order = sorted(
            range(len(groups)),
            key=lambda i: (exact[i] - quotas[i], groups[i].height, -i),
            reverse=True,
        )
        for i in remainder_order[: size - sum(quotas)]:
            quotas[i] += 1

        sampled_groups = []
        # Same reasoning as the random path: an explicit `seed=None` asks
        # for a genuinely random sample, and 42 is already the model default
        # for the reproducible case.
        base_seed = secrets.randbits(32) if seed is None else seed
        for i, (group, quota) in enumerate(zip(groups, quotas, strict=True)):
            if quota:
                sampled_groups.append(
                    group.sample(
                        n=quota,
                        seed=(base_seed + i) % (2**64),
                        with_replacement=False,
                        shuffle=True,
                    )
                )
        return _restore(pl.concat(sampled_groups) if sampled_groups else df.head(0))
