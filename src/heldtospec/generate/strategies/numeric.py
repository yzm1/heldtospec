import random
from collections.abc import Callable
from typing import Any, cast

import numpy as np

from heldtospec.generate.models import ColumnSpec, DataType, DistributionType
from heldtospec.generate.strategies import draw_unique
from heldtospec.log import logger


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

        min_val = self._numeric_bound(self.spec.min_value, -1000, "min_value")
        max_val = self._numeric_bound(self.spec.max_value, 1000, "max_value")

        # Ensure min <= max
        if min_val > max_val:
            min_val, max_val = max_val, min_val

        is_int = self.spec.data_type == DataType.INTEGER

        if self.spec.distribution == DistributionType.SEQUENCE:
            return self._sequence(count, min_val, max_val, is_int)

        if self.spec.distribution == DistributionType.FIXED:
            value = self.spec.distribution_params.get("value", min_val)
            if self.spec.unique and count > 1:
                raise ValueError(
                    f"Column '{self.spec.name}' asks for a fixed value and for "
                    f"unique values; {count} rows cannot be both."
                )
            return cast(list[Any], np.full(count, value).tolist())

        draw_block = self._draw_block(min_val, max_val, is_int)

        if not self.spec.unique:
            return cast(list[Any], draw_block(count).tolist())

        # Uniqueness used to be handled by throwing `data` away and redrawing
        # uniformly, so the requested distribution vanished - normal, fixed and
        # sequence columns all returned the *same* uniform array:
        #
        #   sequence unique=False -> [100, 101, 102, 103, 104, 105, 106, 107]
        #   sequence unique=True  -> [775, 833, 226, 894, 577, 622, 681, 939]
        #   normal   unique=True  -> [131, 815, 467, 342, 119, 279, 793, 303]
        #   fixed    unique=True  -> [775, 833, 226, 894, 577, 622, 681, 939]
        #
        # which is the "byte-identical to UNIFORM" shape `warn_unsupported` was
        # written to prevent, reintroduced one branch further down. Redrawing
        # from the column's own distribution keeps the shape it asked for.
        if is_int:
            span = int(max_val) - int(min_val) + 1
            if count > span:
                raise ValueError(
                    f"Cannot generate {count} unique integers in range "
                    f"[{min_val}, {max_val}]"
                )
            if self.spec.distribution == DistributionType.UNIFORM:
                # Naming the one distribution this shortcut *is*, rather than
                # the one it is known to break. Excluding only NORMAL let
                # EXPONENTIAL through, and a uniform sample is not exponential:
                # with `unique: true` an exponential integer column came back
                # element-for-element identical to a uniform one, which is the
                # very substitution the block above says it was fixing. Written
                # as an allow-list, a distribution added later cannot silently
                # inherit the wrong draw.
                #
                # `np.arange(min, max + 1)` materialised the whole range to pick
                # a handful of values out of it - 385 MiB to draw 5 integers
                # from [1, 50_000_000], and roughly 8 GB for a 32-bit id range.
                # `sample` over a `range` object touches only the values it
                # keeps.
                return random.Random(self._seed).sample(
                    range(int(min_val), int(max_val) + 1), k=count
                )

        return draw_unique(
            lambda: draw_block(1).tolist()[0],
            count,
            f"column '{self.spec.name}' in range [{min_val}, {max_val}]",
        )

    def _numeric_bound(
        self,
        value: int | float | str | None,
        default: int | float,
        field: str,
    ) -> int | float:
        if value is None:
            return default
        if isinstance(value, bool):
            raise TypeError(
                f"Column '{self.spec.name}': {field} must be numeric, got bool"
            )
        if isinstance(value, (int, float)):
            return value
        try:
            parsed = float(value)
        except ValueError as exc:
            raise ValueError(
                f"Column '{self.spec.name}': {field} must be numeric, got {value!r}"
            ) from exc
        return int(parsed) if parsed.is_integer() else parsed

    def _draw_block(
        self, min_val: int | float, max_val: int | float, is_int: bool
    ) -> Callable[[int], np.ndarray[Any, Any]]:
        """Return a callable drawing `n` values from the column's distribution."""
        if self.spec.distribution == DistributionType.NORMAL:
            mean = self.spec.distribution_params.get("mean", (min_val + max_val) / 2)
            std = self.spec.distribution_params.get("std", (max_val - min_val) / 6)

            def draw_normal(n: int) -> np.ndarray[Any, Any]:
                data = self.rng.normal(loc=mean, scale=std, size=n)
                data = np.clip(data, min_val, max_val)
                if is_int:
                    data = np.round(data).astype(int)
                return data

            return draw_normal

        if self.spec.distribution == DistributionType.EXPONENTIAL:
            span = float(max_val) - float(min_val)
            if span <= 0:
                raise ValueError(
                    f"Column '{self.spec.name}': exponential distribution needs "
                    "a range with max_value greater than min_value"
                )
            rate = self.spec.distribution_params.get(
                "rate", self.spec.distribution_params.get("lambda", 1.0 / span)
            )
            if (
                not isinstance(rate, (int, float))
                or isinstance(rate, bool)
                or rate <= 0
            ):
                raise ValueError(
                    f"Column '{self.spec.name}': exponential rate must be a "
                    f"positive number, got {rate!r}"
                )

            # Inverse CDF of an exponential distribution truncated to the
            # declared interval. Unlike clipping an unbounded draw, this does
            # not pile out-of-range values onto max_value.
            cutoff = 1.0 - np.exp(-float(rate) * span)

            def draw_exponential(n: int) -> np.ndarray[Any, Any]:
                uniform = self.rng.random(n)
                data = float(min_val) - np.log1p(-(uniform * cutoff)) / float(rate)
                if is_int:
                    data = np.round(data).astype(int)
                return cast(np.ndarray[Any, Any], data)

            return draw_exponential

        def draw_uniform(n: int) -> np.ndarray[Any, Any]:
            if is_int:
                return self.rng.integers(
                    low=int(min_val), high=int(max_val) + 1, size=n
                )
            return self.rng.uniform(low=float(min_val), high=float(max_val), size=n)

        return draw_uniform

    def _sequence(
        self, count: int, min_val: Any, max_val: Any, is_int: bool
    ) -> list[Any]:
        """Walk from `start` in `step` increments, exactly `count` times.

        This was `np.arange(start, start + count * step, step)`, which is the
        documented numpy hazard: with a float step the endpoint lands on the
        wrong side of a rounding error and the array comes back the wrong
        length.

            start=1 step=0.1 count=3 -> len=4

        A column returning more rows than the table asked for makes
        `pl.DataFrame` raise a shape error at assembly time, naming neither the
        column nor the reason. Multiplying an index vector is exact in length by
        construction.
        """
        start = self.spec.distribution_params.get("start", min_val)
        step = self.spec.distribution_params.get("step", 1)

        if step == 0:
            # `np.arange` raised a bare ZeroDivisionError from inside numpy.
            raise ValueError(
                f"Column '{self.spec.name}': a sequence needs a non-zero step"
            )

        data = np.arange(count) * step + start
        if is_int:
            data = data.astype(int)

        # A sequence walks past whatever bounds the column declared - it has no
        # reason not to - so a spec of [0, 10] happily generated 99. Nothing
        # else in this file lets a column violate its own declared range.
        declared_min = self.spec.min_value
        declared_max = self.spec.max_value
        if len(data):
            low, high = float(data.min()), float(data.max())
            if (declared_min is not None and low < float(declared_min)) or (
                declared_max is not None and high > float(declared_max)
            ):
                logger.warning(
                    "Column '%s' generates a sequence spanning [%s, %s], which "
                    "leaves its declared range [%s, %s]; a sequence is not "
                    "clipped, because clipping it would create duplicates.",
                    self.spec.name,
                    low,
                    high,
                    declared_min,
                    declared_max,
                )

        return cast(list[Any], data.tolist())
