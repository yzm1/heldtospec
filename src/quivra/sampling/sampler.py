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
            # Polars' LazyFrame.sample is available but usually requires full data scan implicitly?
            # Actually pl.LazyFrame.sample(n=size) exists.
            if isinstance(df, pl.LazyFrame):
                return (
                    df.collect()
                    .sample(n=size, seed=seed, with_replacement=False)
                    .lazy()
                )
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
                df_eager = df.collect()
            else:
                df_eager = df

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
