# src/heldtospec/scopes/strategies/sampled.py
from typing import Any, Iterator

import polars as pl
from pydantic import Field, model_validator

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ScopeError
from ...log import logger
from .base import Scope
from .registry import register_scope


class SampledScopeOptions(BaseScopeOptions):
    n: int | None = Field(default=None, ge=0, description="Number of rows to sample.")
    fraction: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Fraction of rows to sample (0.0 to 1.0).",
    )
    seed: int | None = Field(
        default=None, description="Random seed for reproducibility."
    )
    with_replacement: bool = Field(
        default=False, description="Sample with replacement."
    )

    @model_validator(mode="after")
    def validate_sample_params(self) -> "SampledScopeOptions":
        if self.n is None and self.fraction is None:
            raise ValueError("Must specify either 'n' or 'fraction'.")
        if self.n is not None and self.fraction is not None:
            raise ValueError("Cannot specify both 'n' and 'fraction'.")
        return self


@register_scope("sampled")
class SampledScope(Scope):
    scope_name = "sampled"
    options_model = SampledScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        # Options validation is handled by Pydantic model validator
        pass

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, SampledScopeOptions):
            raise ScopeError("Internal: options type mismatch for SampledScope.")

        logger.info(
            f"Task '{task.name}', {self.scope_name}: Sampling (n={opts.n}, fraction={opts.fraction}, seed={opts.seed})."
        )

        # Apply column filters if any
        final_columns = self.resolve_columns(df, opts.columns, opts.exclude_columns)
        df_filtered = df.select(final_columns)

        # Bound before the try: if `.collect()` is what fails, the handler
        # below still needs a name to look at.
        df_collected = None
        try:
            # LazyFrame does not support sample() directly.
            # We must collect, sample, and convert back to lazy.
            # Warning: This materializes the dataset in memory.
            df_collected = df_filtered.collect()

            sampled_df_eager = df_collected.sample(
                n=opts.n,
                fraction=opts.fraction,
                with_replacement=opts.with_replacement,
                seed=opts.seed,
            )

            sampled_df = sampled_df_eager.lazy()

            meta = {
                "scope": self.scope_name,
                "task_name": task.name,
                "sample_n": opts.n,
                "sample_fraction": opts.fraction,
                "sample_seed": opts.seed,
            }
            yield sampled_df, meta

        except Exception as e:
            logger.error(f"Error during sampling: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error during sampling: "
                f"{e}{self._sampling_advice(opts, df_collected)}"
            ) from e

    @staticmethod
    def _sampling_advice(opts: Any, collected: Any) -> str:
        """Name the ways out of the commonest sampling failure.

        A fixed `n` on data that varies in size is an ordinary monitoring
        setup, and the day the table holds fewer rows than `n` the run dies
        with Polars' own message: "cannot take a larger sample than the total
        population when `with_replacement=false`". That names the one option
        which changes the statistics -- rows may repeat -- and not the two that
        do not.
        """
        rows = getattr(collected, "height", None)
        if opts.n is None or rows is None or opts.n <= rows:
            return ""
        return (
            f"\nThe dataset has {rows} row(s) and `n` asks for {opts.n}. Use "
            f"`fraction:` to sample a proportion of whatever is there, lower "
            f"`n`, or set `with_replacement: true` if repeated rows are "
            f"acceptable for this check."
        )
