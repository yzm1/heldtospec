import random
import string
from typing import Any

import rstr

from heldtospec.generate.models import ColumnSpec, DistributionType
from heldtospec.generate.strategies import draw_unique, warn_unsupported


class StringGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        data = []
        unique = self.spec.unique

        # The boolean and temporal strategies both announce a distribution they
        # cannot honour; this one was silent, so `distribution: normal` on a
        # string column produced plain uniform random strings and said nothing -
        # the exact substitution `warn_unsupported` exists to prevent.
        allowed = self.spec.allowed_values
        warn_unsupported(
            self.spec,
            {DistributionType.CATEGORICAL} if allowed else set(),
            "string",
            handles_allowed_values=bool(allowed),
        )

        if self.spec.allowed_values:
            # Categorical
            weights = self.spec.distribution_params.get("weights")
            if unique:
                # Drawing distinct values from a fixed set is sampling without
                # replacement, and asking for more rows than the set holds is a
                # contradiction worth naming - the same treatment the numeric
                # strategy already gave this case.
                if count > len(self.spec.allowed_values):
                    raise ValueError(
                        f"Column '{self.spec.name}' is unique, but {count} rows "
                        f"were requested from {len(self.spec.allowed_values)} "
                        f"allowed values"
                    )
                return self.rng.sample(list(self.spec.allowed_values), k=count)
            data = self.rng.choices(self.spec.allowed_values, weights=weights, k=count)

        elif self.spec.regex_pattern:
            # Use the strategy's isolated RNG so regex generation follows the
            # same seed contract as every other type without touching global
            # random state. rstr is BSD-licensed; the previous AGPL dependency
            # was not appropriate for an Apache-2.0 core runtime closure.
            regex_generator = rstr.Rstr(self.rng)
            draw = lambda: regex_generator.xeger(  # noqa: E731
                self.spec.regex_pattern
            )
            if unique:
                # A pattern like `[AB]` has two inhabitants; retries have to
                # be bounded or the column hangs the run.
                data = draw_unique(
                    draw, count, f"column '{self.spec.name}' (regex_pattern)"
                )
            else:
                data = [draw() for _ in range(count)]

        else:
            # Random string
            min_len = self.spec.distribution_params.get("min_len", 5)
            max_len = self.spec.distribution_params.get("max_len", 15)
            chars = self.spec.distribution_params.get(
                "chars", string.ascii_letters + string.digits
            )
            # `randint` raises "empty range" from deep inside the random module
            # if these are the wrong way round; say which column and which
            # values instead.
            if min_len > max_len:
                raise ValueError(
                    f"Column '{self.spec.name}': min_len ({min_len}) is greater "
                    f"than max_len ({max_len})"
                )
            if min_len < 0:
                raise ValueError(
                    f"Column '{self.spec.name}': min_len must not be negative, "
                    f"got {min_len}"
                )
            if not chars:
                raise ValueError(
                    f"Column '{self.spec.name}': chars is empty, so no string "
                    f"can be generated"
                )

            def draw() -> str:
                length = self.rng.randint(min_len, max_len)
                return "".join(self.rng.choices(chars, k=length))

            if unique:
                data = draw_unique(
                    draw, count, f"column '{self.spec.name}' (random strings)"
                )
            else:
                data = [draw() for _ in range(count)]

        return data
