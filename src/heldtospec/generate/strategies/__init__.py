from collections.abc import Callable
from typing import TypeVar

from heldtospec.generate.models import ColumnSpec, DistributionType

T = TypeVar("T")


def warn_unsupported(
    spec: ColumnSpec,
    supported: set[DistributionType],
    generator: str,
    handles_allowed_values: bool = False,
) -> None:
    """Say so when a declared option is not implemented here.

    Silently substituting uniform for a requested distribution is the shape
    that made `EXPONENTIAL` byte-identical to `UNIFORM` - no test could tell
    the two apart, and a config asking for skew got a flat distribution with
    nothing said.
    """
    from heldtospec.log import logger

    if (
        spec.distribution not in supported
        and spec.distribution != DistributionType.UNIFORM
    ):
        logger.warning(
            "Column '%s' requests distribution '%s', which the %s generator "
            "does not implement - generating uniform values instead.",
            spec.name,
            spec.distribution.value,
            generator,
        )
    if spec.allowed_values and not handles_allowed_values:
        logger.warning(
            "Column '%s' declares allowed_values, which the %s generator does "
            "not implement - the generated values will not come from that set.",
            spec.name,
            generator,
        )


def draw_unique(
    draw: Callable[[], T],
    count: int,
    description: str,
    attempts_per_value: int = 1000,
) -> list[T]:
    """Draw `count` distinct values from `draw()`, or say why it cannot.

    `unique` was declared on `ColumnSpec` and read by exactly one of the four
    strategies. The other three ignored it, so whether a column asked to hold
    distinct values actually did came down to luck:

        string  allowed_values unique=True ->  3/20 distinct
        boolean plain          unique=True ->  2/20 distinct

    A retry loop is the honest general answer - it works for regexes, random
    strings and timestamps alike - but it has to be *bounded*. The unbounded
    version in `numeric.py` hung forever on a range with nothing left to draw,
    which is how a config could make `heldtospec generate` never return.
    """
    seen: set[T] = set()
    values: list[T] = []
    for _ in range(count):
        for _ in range(attempts_per_value):
            value = draw()
            if value not in seen:
                seen.add(value)
                values.append(value)
                break
        else:
            raise ValueError(
                f"Cannot generate {count} unique values for {description}: gave "
                f"up after {attempts_per_value} attempts to find one more "
                f"distinct value beyond the {len(values)} already drawn. The "
                f"range or value set is too small for the number of rows "
                f"requested."
            )
    return values
