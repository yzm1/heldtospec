import logging

import polars as pl

from .models import SamplingConfig, SamplingStrategy

logger = logging.getLogger(__name__)


class DataSampler:
    """Handles data sampling based on configuration."""

    def __init__(self, config: SamplingConfig):
        self.config = config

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
                # Optimize: Avoid full collect() using deterministic hash sampling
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

                # 2. Calculate fraction + buffer (10%)
                # Add buffer to ensure we get enough rows after filtering
                fraction = (size / total_rows) * 1.1
                if fraction >= 1.0:
                    return df

                # 3. Use hash(row_index) for deterministic pseudo-random sampling
                # Modulo 1e8 for precision
                mod = 100_000_000
                threshold = int(fraction * mod)

                # Use provided seed for hash stability
                hash_seed = seed if seed is not None else 42

                return (
                    df.with_row_index("_quivra_idx")
                    .filter(
                        (pl.col("_quivra_idx").hash(seed=hash_seed) % mod) < threshold
                    )
                    .drop("_quivra_idx")
                    .head(size)  # Clamp to exact requested size
                )

            # DataFrame (eager)
            return df.sample(n=size, seed=seed, with_replacement=False)

        # STRATIFIED strategy (Placeholder)
        if strategy == SamplingStrategy.STRATIFIED:
            strat_col = self.config.stratify_col
            if not strat_col:
                logger.warning(
                    "Stratified sampling requested but 'stratify_col' is missing. Falling back to HEAD."
                )
                return df.head(size)

            # naive implementation: collect -> groupby -> sample -> concat
            logger.warning("Stratified sampling forces materialization.")
            if isinstance(df, pl.LazyFrame):
                df = df.collect()

            # Stratified sampling logic on DataFrame
            # Calculate sample size per group? Or total size divided?
            # For simplicity, let's assume 'size' is total size.
            # We'll punt on complex stratified implementation for now or implement a simple one.
            # Simple approach: Sample min(group_len, size/num_groups) for equal representation?
            # Or proportional?
            # Let's fallback to head with a warning for now as it's High complexity.
            logger.warning(
                "Stratified sampling not fully implemented yet. Falling back to HEAD."
            )
            return df.head(size)

        # AUTO or Fallback
        return df.head(size)
