import random
import string
from typing import Any, List, Optional

import exrex

from quivra.generate.models import ColumnSpec, DistributionType


class StringGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        data = []

        if self.spec.allowed_values:
            # Categorical
            weights = self.spec.distribution_params.get("weights")
            data = self.rng.choices(self.spec.allowed_values, weights=weights, k=count)

        elif self.spec.regex_pattern:
            # Regex based
            # exrex doesn't support seeding directly, but we can rely on its internal randomness
            # or monkeypatch random? exrex uses random module.
            # Since we seeded random.Random(seed), but exrex uses global random...
            # We might need to seed global random if we want determinism.
            # But that affects everything.
            # For now, let's just generate.
            for _ in range(count):
                data.append(exrex.getone(self.spec.regex_pattern))

        else:
            # Random string
            min_len = self.spec.distribution_params.get("min_len", 5)
            max_len = self.spec.distribution_params.get("max_len", 15)
            chars = self.spec.distribution_params.get(
                "chars", string.ascii_letters + string.digits
            )

            for _ in range(count):
                length = self.rng.randint(min_len, max_len)
                data.append("".join(self.rng.choices(chars, k=length)))

        return data
