import random
from datetime import datetime, timedelta
from typing import Any

from quivra.generate.models import ColumnSpec, DataType
from quivra.generate.strategies import draw_unique, warn_unsupported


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
            min_val = self._parse(min_val, "min_value")
        if isinstance(max_val, str):
            max_val = self._parse(max_val, "max_value")

        # Ensure min <= max
        if min_val > max_val:
            min_val, max_val = max_val, min_val

        delta = max_val - min_val
        total_seconds = delta.total_seconds()

        to_date = self.spec.data_type == DataType.DATE

        def draw() -> Any:
            random_seconds = self.rng.uniform(0, total_seconds)
            dt = min_val + timedelta(seconds=random_seconds)
            return dt.date() if to_date else dt

        # `unique` was read by the numeric strategy alone, so a timestamp column
        # asked for distinct values got whatever the draws happened to produce.
        # It matters most for a DATE column, where a year-wide range holds 365
        # values however many rows are asked for.
        if self.spec.unique:
            return draw_unique(
                draw,
                count,
                f"column '{self.spec.name}' between {min_val} and {max_val}",
            )

        return [draw() for _ in range(count)]

    def _parse(self, value: str, field: str) -> datetime:
        """Turn an ISO string into a datetime, naming the column if it will not.

        `fromisoformat` raises `Invalid isoformat string: 'yesterday'` with no
        hint as to which column or setting it came from.
        """
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                f"Column '{self.spec.name}': {field} {value!r} is not an ISO "
                f"date or datetime ({exc})"
            ) from exc
