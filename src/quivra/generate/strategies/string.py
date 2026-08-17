import random
import string
from typing import Any, List, Optional

import exrex

from quivra.generate.models import ColumnSpec, DistributionType


class StringGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self._seed = seed
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        data = []

        if self.spec.allowed_values:
            # Categorical
            weights = self.spec.distribution_params.get("weights")
            data = self.rng.choices(self.spec.allowed_values, weights=weights, k=count)

        elif self.spec.regex_pattern:
            # exrex draws from the *global* `random` module, not from our
            # seeded `self.rng`, so a regex column ignored the seed entirely:
            #
            #   regex column, same seed twice:
            #     ['VWD', 'QIL', 'RBX', 'LEQ'] ['HZZ', 'ENC', 'HYC', 'FKK']
            #   reproducible: False
            #
            # while every other column type reproduced. `--seed` promises the
            # same data from the same inputs, and one column type quietly
            # opting out is worse than not offering the flag.
            #
            # Seeding the global module and restoring the previous state gives
            # determinism without leaking a reseed into the rest of the
            # process - which is what the original comment was rightly wary of.
            previous_state = random.getstate()
            try:
                random.seed(self._seed)
                for _ in range(count):
                    data.append(exrex.getone(self.spec.regex_pattern))
            finally:
                random.setstate(previous_state)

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
