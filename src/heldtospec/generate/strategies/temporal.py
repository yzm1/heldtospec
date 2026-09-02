import random
from datetime import date, datetime, time, timedelta
from typing import Any

from heldtospec.generate.models import ColumnSpec, DataType, DistributionType
from heldtospec.generate.strategies import draw_unique, warn_unsupported

# A temporal column with no declared bounds used to default to "the year up to
# `datetime.now()`", which makes the wall clock a hidden input to generation.
# Two seeded runs a moment apart produced different data:
#
#   run1: 2026-04-19 15:40:12.753045
#   run2: 2026-04-19 15:40:12.763187
#
# breaking what the docs promise of `--seed` - "a fixed seed reproduces their
# values" - and the product standard that "the same config, inputs, plugin set,
# and seed produce the same ordered result". Every other strategy derives its
# default window from the spec alone, so this one now does too. A config that
# wants recent timestamps says so with `min_value`/`max_value`.
DEFAULT_WINDOW_START = datetime(2020, 1, 1)
DEFAULT_WINDOW_END = datetime(2021, 1, 1)


class TemporalGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        allowed = self.spec.allowed_values
        warn_unsupported(
            self.spec,
            {DistributionType.CATEGORICAL} if allowed else set(),
            "temporal",
            handles_allowed_values=bool(allowed),
        )

        if allowed:
            values = [self._coerce_allowed(value) for value in allowed]
            if self.spec.unique:
                if count > len(values):
                    raise ValueError(
                        f"Column '{self.spec.name}' is unique, but {count} rows "
                        f"were requested from {len(values)} allowed values"
                    )
                return self.rng.sample(values, k=count)
            weights = self.spec.distribution_params.get("weights")
            return self.rng.choices(values, weights=weights, k=count)

        min_val = self._resolve_bound(
            self.spec.min_value, DEFAULT_WINDOW_START, "min_value"
        )
        max_val = self._resolve_bound(
            self.spec.max_value, DEFAULT_WINDOW_END, "max_value"
        )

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

    def _resolve_bound(
        self, value: int | float | str | None, default: datetime, field: str
    ) -> datetime:
        if value is None:
            return default
        if isinstance(value, str):
            return self._parse(value, field)
        raise TypeError(
            f"Column '{self.spec.name}': {field} must be an ISO date or "
            f"datetime string, got {type(value).__name__}"
        )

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

    def _coerce_allowed(self, value: Any) -> date | datetime:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, date):
            parsed = datetime.combine(value, time.min)
        elif isinstance(value, str):
            parsed = self._parse(value, "allowed_values entry")
        else:
            raise TypeError(
                f"Column '{self.spec.name}': allowed_values entries must be ISO "
                f"date/datetime strings or date objects, got {type(value).__name__}"
            )
        return parsed.date() if self.spec.data_type == DataType.DATE else parsed
