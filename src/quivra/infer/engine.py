from datetime import datetime
from typing import List, Optional

import polars as pl

from ..log import logger
from .completeness import analyze_completeness
from .dtype_mapper import map_polars_dtype
from .enums import analyze_categorical
from .patterns import detect_common_pattern
from .ranges import analyze_numeric_range, analyze_string_length
from .strategy import InferenceStrategy
from .types import ColumnProfile, InferredSchema
from .uniqueness import analyze_uniqueness


class SchemaInferer:
    #: Strategies this engine actually implements. `InferenceStrategy` also
    #: declares STATISTICAL, whose docstring promises rules derived from mean
    #: and stddev ("range_check based on 3-sigma bounds"). Nothing implements
    #: it: the branch below handles RELAXED and STRICT, and STATISTICAL fell
    #: through both, behaving identically to STRICT with nothing said -
    #:
    #:     STRICT       -> nullable=False
    #:     RELAXED      -> nullable=True
    #:     STATISTICAL  -> nullable=False
    #:
    #: `SchemaInferer(strategy=...)` is public API, so a caller could ask for
    #: it and quietly get something else.
    _IMPLEMENTED_STRATEGIES = frozenset(
        {InferenceStrategy.STRICT, InferenceStrategy.RELAXED}
    )

    def __init__(self, strategy: InferenceStrategy = InferenceStrategy.STRICT):
        if strategy not in self._IMPLEMENTED_STRATEGIES:
            logger.warning(
                "Inference strategy %s is not implemented - falling back to "
                "STRICT. Rules will be derived from observed values only.",
                strategy.name,
            )
            strategy = InferenceStrategy.STRICT
        self.strategy = strategy

    def infer(self, df: pl.DataFrame) -> InferredSchema:
        """
        Infers schema from a Polars DataFrame.
        """
        row_count = len(df)
        columns: list[ColumnProfile] = []

        for col_name in df.columns:
            series = df[col_name]

            # 1. Base Type
            inferred_type = map_polars_dtype(series.dtype)

            # 2. Completeness
            null_pct, nullable = analyze_completeness(series)
            if self.strategy == InferenceStrategy.RELAXED and not nullable:
                nullable = True  # In relaxed mode, we assume things can be null even if not seen yet
            elif self.strategy == InferenceStrategy.STRICT:
                pass  # nullable remains what was observed

            # 3. Uniqueness
            unique_pct = analyze_uniqueness(series)

            # 4. Ranges & Stats
            min_val, max_val, mean_val, std_val = analyze_numeric_range(series)
            min_len, max_len = analyze_string_length(series)

            # 5. Enums
            allowed_values = analyze_categorical(series)

            # 6. Pattern Detection
            pattern = detect_common_pattern(series)

            # 7. Sample values
            # Take top 5 non-null values
            sample_values = series.drop_nulls().head(5).to_list()

            columns.append(
                ColumnProfile(
                    name=col_name,
                    inferred_type=inferred_type,
                    nullable=nullable,
                    null_percentage=null_pct,
                    unique_percentage=unique_pct,
                    source_dtype=str(series.dtype),
                    min_value=min_val,
                    max_value=max_val,
                    mean=mean_val,
                    stddev=std_val,
                    min_length=min_len,
                    max_length=max_len,
                    pattern_regex=pattern,
                    allowed_values=allowed_values,
                    sample_values=sample_values,
                )
            )

        return InferredSchema(
            columns=columns,
            row_sample_size=row_count,
            inference_timestamp=datetime.now().isoformat(),
            confidence=1.0,  # Placeholder
        )
