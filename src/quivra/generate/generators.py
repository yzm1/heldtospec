import zlib
from typing import Any, Dict, List

import polars as pl

from quivra.generate.models import DataType, GenerationPlan, TableSpec
from quivra.generate.strategies.boolean import BooleanGenerator
from quivra.generate.strategies.numeric import NumericGenerator
from quivra.generate.strategies.string import StringGenerator
from quivra.generate.strategies.temporal import TemporalGenerator


class DataGenerator:
    def __init__(self, plan: GenerationPlan):
        self.plan = plan

    def generate(self) -> dict[str, pl.DataFrame]:
        results = {}

        for table_spec in self.plan.tables:
            df = self._generate_table(table_spec)
            results[table_spec.name] = df

        return results

    @staticmethod
    def _column_seed(table_seed: int | None, column_name: str) -> int | None:
        """Derive a per-column seed from the table's.

        Every column generator used to be handed `spec.seed` unchanged, so two
        columns of the same type and range produced byte-identical data:

            ┌─────┬─────┬─────┐
            │ a   ┆ b   ┆ id  │
            ╞═════╪═════╪═════╡
            │ 90  ┆ 90  ┆ 86  │
            │ 774 ┆ 774 ┆ 695 │
            │ 655 ┆ 655 ┆ 976 │
            └─────┴─────┴─────┘

        For synthetic *test* data that is close to useless: the point of
        generating a dataset is usually to exercise correlation, joins,
        cross-column uniqueness or drift, and every same-typed pair came out
        perfectly correlated.

        Derived from the column *name* rather than its position, so reordering
        columns does not change the data, and with `crc32` rather than `hash()`
        because `hash()` on a string is randomised per process - which would
        trade a correlation bug for a reproducibility one.
        """
        if table_seed is None:
            return None
        return (table_seed + zlib.crc32(column_name.encode("utf-8"))) % (2**32)

    def _generate_table(self, spec: TableSpec) -> pl.DataFrame:
        data = {}

        for col_spec in spec.columns:
            seed = self._column_seed(spec.seed, col_spec.name)

            # Determine generator
            if col_spec.data_type in [DataType.INTEGER, DataType.FLOAT]:
                gen = NumericGenerator(col_spec, seed=seed)
            elif col_spec.data_type == DataType.STRING:
                gen = StringGenerator(col_spec, seed=seed)
            elif col_spec.data_type in [DataType.DATE, DataType.DATETIME]:
                gen = TemporalGenerator(col_spec, seed=seed)
            elif col_spec.data_type == DataType.BOOLEAN:
                gen = BooleanGenerator(col_spec, seed=seed)
            else:
                # Fallback to string
                gen = StringGenerator(col_spec, seed=seed)

            col_data = gen.generate(spec.row_count)
            data[col_spec.name] = col_data

        return pl.DataFrame(data)
