import random
import zlib
from typing import Any, Protocol

import polars as pl

from heldtospec.generate.models import (
    ColumnSpec,
    DataType,
    GenerationPlan,
    TableSpec,
)
from heldtospec.generate.strategies.boolean import BooleanGenerator
from heldtospec.generate.strategies.numeric import NumericGenerator
from heldtospec.generate.strategies.string import StringGenerator
from heldtospec.generate.strategies.temporal import TemporalGenerator
from heldtospec.log import logger


class ColumnGenerator(Protocol):
    def generate(self, count: int) -> list[Any]: ...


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
                gen: ColumnGenerator = NumericGenerator(col_spec, seed=seed)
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
            data[col_spec.name] = self._apply_nulls(
                col_data, col_spec, self._column_seed(spec.seed, col_spec.name)
            )

        return pl.DataFrame(data)

    @staticmethod
    def _apply_nulls(
        values: list[Any], col_spec: ColumnSpec, seed: int | None
    ) -> list[Any]:
        """Punch nulls into a generated column.

        `nullable` and `null_probability` are declared on `ColumnSpec` and were
        read by no strategy at all - `grep -rn "null_probability" strategies/`
        found nothing - so a column asking for half its values to be missing
        got none:

            integer   nullable=True null_probability=0.5 -> nulls: 0/20
            string    nullable=True null_probability=0.5 -> nulls: 0/20
            boolean   nullable=True null_probability=0.5 -> nulls: 0/20
            date      nullable=True null_probability=0.5 -> nulls: 0/20

        Exercising null handling is one of the main reasons to generate test
        data, so the setting quietly doing nothing meant those tests were
        passing against data that could not fail them.

        Applied here rather than in each strategy: it is identical for every
        type, and four copies would be four chances to diverge. A `unique`
        column is left alone - nulls would defeat the uniqueness it was asked
        for, and the two settings together have no sensible reading.
        """
        if not col_spec.nullable or col_spec.null_probability <= 0:
            return values
        if col_spec.unique:
            logger.warning(
                "Column '%s' is both unique and nullable; generating no nulls, "
                "since they would defeat the uniqueness requested.",
                col_spec.name,
            )
            return values

        rng = random.Random(seed)
        return [
            None if rng.random() < col_spec.null_probability else value
            for value in values
        ]
