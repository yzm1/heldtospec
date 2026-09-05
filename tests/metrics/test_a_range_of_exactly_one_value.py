"""`range_check(min=5, max=5)` is the strictest range, not a mistake.

The constructor refuses a range no value can satisfy -- `min` above `max` --
and that comparison sits one step away from also refusing `min` equal to
`max`. Nothing recorded which side equality falls on.

Equal bounds are a real rule. "Every row must hold exactly this value" is what
somebody writing `min: 5, max: 5` means, and it is the natural way to say it
with a metric whose parameters are a floor and a ceiling. Rejecting it turns a
working config into a `ValueError` at metric time, with a message accusing the
user of an invalid range they did not write.

`RangeValidator` in `validation/builtin_validators.py` answers the same
question about the same shape, and is asserted the same way in
`tests/unit/validation/test_a_bound_includes_the_value_it_names.py`. Two
places in the codebase take a floor and a ceiling; they should not disagree
about the degenerate case, and now neither can move alone.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metrics.validity.ranges import range_check


def _percent(values: list[float], **bounds) -> float:
    return range_check(pl.LazyFrame({"v": values}), **bounds).value


class TestBoundsThatAreEqual:
    def test_every_row_holding_that_value_scores_full_marks(self):
        assert _percent([5.0, 5.0, 5.0], min=5, max=5) == 100.0

    def test_anything_else_is_outside_it(self):
        assert _percent([5.0, 5.0, 4.999], min=5, max=5) == pytest.approx(200 / 3)

    def test_nothing_matching_scores_zero(self):
        assert _percent([4.0, 6.0], min=5, max=5) == 0.0


class TestBoundsThatCross:
    def test_a_range_no_value_can_satisfy_is_refused(self):
        """Non-vacuity for the class above: the check is still there, and it
        still fires one step further out."""
        with pytest.raises(ValueError, match="Invalid range"):
            range_check(pl.LazyFrame({"v": [1.0]}), min=5, max=4)

    def test_the_message_names_both_bounds(self):
        with pytest.raises(ValueError) as raised:
            range_check(pl.LazyFrame({"v": [1.0]}), min=5, max=4)

        assert "5" in str(raised.value) and "4" in str(raised.value)


class TestTheOrdinaryBoundsAreStillInclusive:
    """Stated here beside the degenerate case, because the same comparison
    decides both and a reader arriving at this file should not have to go
    looking for the general rule."""

    @pytest.mark.parametrize("value", [1.0, 5.0, 10.0], ids=["min", "middle", "max"])
    def test_a_value_on_or_inside_the_bounds_counts(self, value: float):
        assert _percent([value], min=1, max=10) == 100.0

    @pytest.mark.parametrize("value", [0.999, 10.001], ids=["below", "above"])
    def test_a_value_just_outside_does_not(self, value: float):
        assert _percent([value], min=1, max=10) == 0.0
