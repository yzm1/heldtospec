import random
from typing import Any

from heldtospec.generate.models import ColumnSpec, DistributionType
from heldtospec.generate.strategies import warn_unsupported


class BooleanGenerator:
    def __init__(self, spec: ColumnSpec, seed: int | None = None):
        self.spec = spec
        self.rng = random.Random(seed)

    def generate(self, count: int) -> list[Any]:
        # `allowed_values` on a boolean column is not an exotic request - it is
        # how the planner recognises a boolean column in the first place, from
        # `allowed_values: [true, false]`. Warning that the option is
        # unimplemented while generating exactly those two values was noise.
        allowed = self.spec.allowed_values
        warn_unsupported(
            self.spec,
            {DistributionType.CATEGORICAL} if allowed else set(),
            "boolean",
            handles_allowed_values=bool(allowed),
        )

        if allowed:
            for value in allowed:
                if not isinstance(value, bool):
                    raise ValueError(
                        f"Column '{self.spec.name}' is a boolean column, but "
                        f"allowed_values contains {value!r}"
                    )
            if self.spec.unique:
                if count > len(allowed):
                    raise ValueError(
                        f"Column '{self.spec.name}' is unique, but {count} rows "
                        f"were requested from {len(allowed)} allowed values"
                    )
                return self.rng.sample(list(allowed), k=count)
            weights = self.spec.distribution_params.get("weights")
            return self.rng.choices(list(allowed), weights=weights, k=count)

        true_prob = self.spec.distribution_params.get("true_probability", 0.5)
        # `distribution_params` is `dict[str, Any]`, so pydantic cannot bound
        # this the way it bounds `null_probability` on the model. Unbounded, it
        # failed exactly the way that field's comment describes: the natural
        # way to write "50%" produced an all-True column and said nothing.
        #
        #   true_probability=1.5  -> [True, True, True, True, True, True]
        #   true_probability=-0.5 -> [False, False, False, False, False, False]
        #
        # `random.choices` builds cumulative weights and bisects them, which
        # assumes they ascend; a negative second weight breaks that assumption
        # without raising.
        if not isinstance(true_prob, (int, float)) or isinstance(true_prob, bool):
            raise ValueError(
                f"Column '{self.spec.name}': true_probability must be a number "
                f"between 0 and 1, got {true_prob!r}"
            )
        if not 0.0 <= true_prob <= 1.0:
            raise ValueError(
                f"Column '{self.spec.name}': true_probability must be between "
                f"0 and 1, got {true_prob}. To express 50%, write 0.5."
            )

        # A boolean column holds two distinct values, so `unique` is satisfiable
        # only up to two rows. This used to be ignored outright - a unique
        # boolean column returned 2/20 distinct values and no complaint.
        if self.spec.unique:
            if count > 2:
                raise ValueError(
                    f"Column '{self.spec.name}' is unique, but a boolean column "
                    f"has only two possible values and {count} rows were "
                    f"requested."
                )
            return [True, False][:count]

        return self.rng.choices(
            [True, False], weights=[true_prob, 1 - true_prob], k=count
        )
