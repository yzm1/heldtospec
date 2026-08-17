import random
from typing import Any, List, Optional

from quivra.generate.models import ColumnSpec
from quivra.generate.strategies import warn_unsupported


class BooleanGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        warn_unsupported(self.spec, set(), "boolean")

        true_prob = self.spec.distribution_params.get("true_probability", 0.5)
        return self.rng.choices(
            [True, False], weights=[true_prob, 1 - true_prob], k=count
        )
