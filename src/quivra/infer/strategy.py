from enum import Enum, auto


class InferenceStrategy(Enum):
    """
    Strategy to use for schema inference.

    STRICT: Generates exact validation rules.
            e.g., if no nulls are seen, enforces `null_percentage(max=0)`.
            If range is 1-100, enforces `range_check(min=1, max=100)`.

    RELAXED: Allows flexibility for unseen data.
            e.g., if no nulls are seen, might still allow them (nullable=True).
            Ranges are padded or ignored.

    STATISTICAL: Uses statistical properties (mean, stddev) to define rules.
                 e.g., `range_check` based on 3-sigma bounds.
    """

    STRICT = auto()
    RELAXED = auto()
    STATISTICAL = auto()
