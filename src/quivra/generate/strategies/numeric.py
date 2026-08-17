import random
from typing import Any, List, Optional

import numpy as np

from quivra.generate.models import ColumnSpec, DataType, DistributionType
from quivra.log import logger


class NumericGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self._seed = seed
        self.rng = np.random.default_rng(seed)

    def generate(self, count: int) -> list[Any]:
        # A numeric column can carry `allowed_values` - `contracts/generator.py`
        # emits them, and `generate/planner.py` sets distribution=CATEGORICAL
        # whenever a config declares them - and this fell through to the
        # uniform fallback, so the values ignored the set entirely:
        #
        #   numeric CATEGORICAL: [100, 38, 22, 57, 40, 27, 13, 60]
        #                        -> respects allowed_values: False
        #   string  CATEGORICAL: ['green', 'green', 'green', 'red']
        #                        -> respects allowed_values: True
        #
        # The string strategy had honoured it all along, so a numeric column
        # was the one case that generated data violating its own spec.
        if self.spec.allowed_values:
            weights = self.spec.distribution_params.get("weights")
            picker = random.Random(self._seed)
            if self.spec.unique:
                if count > len(self.spec.allowed_values):
                    raise ValueError(
                        f"Cannot generate {count} unique values from "
                        f"{len(self.spec.allowed_values)} allowed values"
                    )
                return picker.sample(list(self.spec.allowed_values), k=count)
            return picker.choices(
                list(self.spec.allowed_values), weights=weights, k=count
            )

        min_val = self.spec.min_value if self.spec.min_value is not None else -1000
        max_val = self.spec.max_value if self.spec.max_value is not None else 1000

        # Ensure min <= max
        if min_val > max_val:
            min_val, max_val = max_val, min_val

        if self.spec.distribution == DistributionType.UNIFORM:
            if self.spec.data_type == DataType.INTEGER:
                data = self.rng.integers(
                    low=int(min_val), high=int(max_val) + 1, size=count
                )
            else:
                data = self.rng.uniform(
                    low=float(min_val), high=float(max_val), size=count
                )

        elif self.spec.distribution == DistributionType.NORMAL:
            mean = self.spec.distribution_params.get("mean", (min_val + max_val) / 2)
            std = self.spec.distribution_params.get("std", (max_val - min_val) / 6)
            data = self.rng.normal(loc=mean, scale=std, size=count)

            # Clip to range
            data = np.clip(data, min_val, max_val)

            if self.spec.data_type == DataType.INTEGER:
                data = np.round(data).astype(int)

        elif self.spec.distribution == DistributionType.SEQUENCE:
            start = self.spec.distribution_params.get("start", min_val)
            step = self.spec.distribution_params.get("step", 1)
            data = np.arange(start, start + count * step, step)
            if self.spec.data_type == DataType.INTEGER:
                data = data.astype(int)

        elif self.spec.distribution == DistributionType.FIXED:
            val = self.spec.distribution_params.get("value", min_val)
            data = np.full(count, val)

        else:
            # EXPONENTIAL lands here. It produced output byte-identical to
            # UNIFORM, so a config asking for a skewed distribution silently
            # got a flat one and no test could tell the difference. Say so
            # rather than pretending.
            logger.warning(
                "Column '%s' requests distribution '%s', which the numeric "
                "generator does not implement - generating uniform values "
                "instead.",
                self.spec.name,
                self.spec.distribution.value,
            )
            if self.spec.data_type == DataType.INTEGER:
                data = self.rng.integers(
                    low=int(min_val), high=int(max_val) + 1, size=count
                )
            else:
                data = self.rng.uniform(
                    low=float(min_val), high=float(max_val), size=count
                )

        # Handle uniqueness if requested (naive approach for now)
        if self.spec.unique:
            if (
                count > (max_val - min_val + 1)
                and self.spec.data_type == DataType.INTEGER
            ):
                raise ValueError(
                    f"Cannot generate {count} unique integers in range [{min_val}, {max_val}]"
                )

            if self.spec.data_type == DataType.INTEGER:
                # Use choice without replacement
                data = self.rng.choice(
                    np.arange(min_val, max_val + 1), size=count, replace=False
                )
            else:
                # Floats: collisions are vanishingly rare over a continuous
                # range, but "rare" is not "guaranteed", and the column asked
                # for a guarantee. Deduplicate rather than hope.
                seen: set[float] = set()
                unique_values = []
                for value in data.tolist():
                    while value in seen:
                        value = float(self.rng.uniform(min_val, max_val))
                    seen.add(value)
                    unique_values.append(value)
                data = np.array(unique_values)

        return data.tolist()
