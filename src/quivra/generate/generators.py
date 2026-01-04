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

    def _generate_table(self, spec: TableSpec) -> pl.DataFrame:
        data = {}

        for col_spec in spec.columns:
            # Determine generator
            if col_spec.data_type in [DataType.INTEGER, DataType.FLOAT]:
                gen = NumericGenerator(col_spec, seed=spec.seed)
            elif col_spec.data_type == DataType.STRING:
                gen = StringGenerator(col_spec, seed=spec.seed)
            elif col_spec.data_type in [DataType.DATE, DataType.DATETIME]:
                gen = TemporalGenerator(col_spec, seed=spec.seed)
            elif col_spec.data_type == DataType.BOOLEAN:
                gen = BooleanGenerator(col_spec, seed=spec.seed)
            else:
                # Fallback to string
                gen = StringGenerator(col_spec, seed=spec.seed)

            col_data = gen.generate(spec.row_count)
            data[col_spec.name] = col_data

        return pl.DataFrame(data)
