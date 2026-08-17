import random
from datetime import date, datetime, timedelta
from typing import Any, List, Optional

from quivra.generate.models import ColumnSpec, DataType
from quivra.generate.strategies import warn_unsupported


class TemporalGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        # This generator implements no distributions at all, so anything other
        # than uniform was silently ignored.
        warn_unsupported(self.spec, set(), "temporal")

        min_val = self.spec.min_value
        max_val = self.spec.max_value

        # Defaults
        if not min_val:
            min_val = datetime.now() - timedelta(days=365)
        if not max_val:
            max_val = datetime.now()

        # Convert to datetime if strings
        if isinstance(min_val, str):
            min_val = datetime.fromisoformat(min_val)
        if isinstance(max_val, str):
            max_val = datetime.fromisoformat(max_val)

        # Ensure min <= max
        if min_val > max_val:
            min_val, max_val = max_val, min_val

        delta = max_val - min_val
        total_seconds = delta.total_seconds()

        data = []
        for _ in range(count):
            random_seconds = self.rng.uniform(0, total_seconds)
            dt = min_val + timedelta(seconds=random_seconds)

            if self.spec.data_type == DataType.DATE:
                data.append(dt.date())
            else:
                data.append(dt)

        return data
