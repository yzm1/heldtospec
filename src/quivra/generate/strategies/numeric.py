import random
from typing import Any, List, Optional

import numpy as np

from quivra.generate.models import ColumnSpec, DataType, DistributionType


class NumericGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = np.random.default_rng(seed)

    def generate(self, count: int) -> list[Any]:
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
            # Fallback to uniform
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
                # For floats, collisions are rare, but we can check
                pass

        return data.tolist()
