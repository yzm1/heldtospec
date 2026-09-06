"""What counts as a text column, asked once instead of twice.

Two modules answered it. `metrics/string_checks.py` accepted `(String, Utf8,
Categorical)`; `metrics/validity/strings.py` accepted `(String, Utf8)`. On a
Categorical column -- which is what Polars gives you for a low-cardinality
text field, so status codes, country codes, currency codes -- the two
families of text metric behaved differently, and both wrongly:

    string_length_range          value=None, "not a string type (Categorical)"
    leading_trailing_whitespace  value=None, "not a string type (Categorical)"
    encoding_check               MetricError: expected String type, got: cat
    uuid_format                  MetricError: expected String type, got: cat

The second pair is the worse half, and it is not a skip. Listing
`Categorical` in the accepted dtypes let the column past the very guard that
exists to keep it out of `.str`, and Polars refused it a few lines later --
so a Categorical column did not go unchecked, it failed the whole run with
exit 4.

Listing it was the right intent and the wrong mechanism: a Categorical column
*is* text, and a validation tool that quietly skips one is reporting success
on data it never looked at. Both modules now share `metrics/text_columns.py`,
which accepts the dtype and casts to `String` before `.str` sees it. `Enum`
is included on the same reasoning.

The tests are parameterised over both the dtype and the metric, because the
defect was neither "this dtype is mishandled" nor "this metric is broken" but
the cross product: which metric you asked decided which of the two wrong
answers you got.
"""

from __future__ import annotations

import functools

import polars as pl
import pytest

from heldtospec.metric_result import MetricResult
from heldtospec.metrics.text_columns import TEXT_DTYPES, resolve_text_column

#: One metric from each module, so a regression in either is visible here.
#: `string_length_range` takes bounds; the rest take the frame alone.
FROM_VALIDITY = ["string_length_range", "leading_trailing_whitespace"]
FROM_STRING_CHECKS = [
    "encoding_check",
    "uuid_format",
    "email_format",
    "json_parseable",
]
TEXT_METRICS = FROM_VALIDITY + FROM_STRING_CHECKS

VALUES = ["ab", "abcd", "a"]


def _frame(dtype_name: str) -> pl.LazyFrame:
    frame = pl.LazyFrame({"c": VALUES})
    if dtype_name == "String":
        return frame
    if dtype_name == "Categorical":
        return frame.with_columns(pl.col("c").cast(pl.Categorical))
    if dtype_name == "Enum":
        return frame.with_columns(pl.col("c").cast(pl.Enum(VALUES)))
    raise AssertionError(dtype_name)


@functools.lru_cache(maxsize=1)
def _metrics() -> dict:
    """Discovery once per process, not once per test.

    Called per test this file ran in 65 seconds; the work is identical every
    time and the suite pays for it 37 times over.
    """
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metadata

    discover_and_load_all_metrics()
    return get_all_metadata()


def _call(metric_name: str, frame: pl.LazyFrame) -> MetricResult:
    metric = _metrics()[metric_name].callable
    if metric_name == "string_length_range":
        return metric(frame, min_length=1, max_length=10)
    return metric(frame)


class TestEveryTextDtypeReachesEveryTextMetric:
    @pytest.mark.parametrize("metric_name", TEXT_METRICS)
    @pytest.mark.parametrize("dtype_name", ["String", "Categorical", "Enum"])
    def test_a_text_column_is_measured_whatever_its_dtype(
        self, metric_name: str, dtype_name: str
    ):
        """Neither a refusal nor a crash. Before this, half these cells were
        `value=None` and half were `MetricError`."""
        result = _call(metric_name, _frame(dtype_name))

        assert result.error is None
        assert result.value is not None

    @pytest.mark.parametrize("metric_name", TEXT_METRICS)
    def test_the_answer_does_not_depend_on_the_dtype(self, metric_name: str):
        """The differential assertion. The three frames hold the same values,
        so the same metric must return the same number -- which is a stronger
        claim than each of them merely returning *something*."""
        answers = {
            _call(metric_name, _frame(name)).value
            for name in ("String", "Categorical", "Enum")
        }

        assert len(answers) == 1, f"{metric_name} disagreed across dtypes: {answers}"

    @pytest.mark.parametrize("metric_name", TEXT_METRICS)
    def test_a_numeric_column_is_skipped_and_not_failed(self, metric_name: str):
        """Non-vacuity for the whole class, and the contract that made
        widening safe: at `scope: each_column` a text metric meets numeric
        columns constantly, so the answer is a soft `None` with a reason, not
        an error that fails the run."""
        result = _call(metric_name, pl.LazyFrame({"c": [1, 2, 3]}))

        assert result.value is None
        assert result.error is None
        assert "not a string type" in result.details["reason"]


class TestTheResolverItself:
    def test_a_categorical_column_arrives_as_a_string_column(self):
        """The mechanism. `.str` refuses Categorical, so accepting the dtype
        without casting is what turned a skip into a crash."""
        resolved = resolve_text_column(_frame("Categorical"), "m")

        assert not isinstance(resolved, MetricResult)
        column, frame = resolved
        assert frame.collect_schema()[column] == pl.String

    def test_an_enum_column_does_too(self):
        """`pl.Enum` carries its category list, so `dtype == pl.Enum` is
        False for every real Enum column and a membership test misses them.
        The dtype has to be matched on its class."""
        resolved = resolve_text_column(_frame("Enum"), "m")

        assert not isinstance(resolved, MetricResult)
        column, frame = resolved
        assert frame.collect_schema()[column] == pl.String

    def test_a_string_column_is_handed_back_unchanged(self):
        frame = _frame("String")

        resolved = resolve_text_column(frame, "m")

        assert not isinstance(resolved, MetricResult)
        assert resolved[1] is frame

    def test_an_all_null_column_is_measured_rather_than_refused(self):
        """A column of nulls has no dtype worth objecting to, and refusing it
        would make an empty text column indistinguishable from a numeric
        one."""
        resolved = resolve_text_column(pl.LazyFrame({"c": [None, None]}), "m")

        assert not isinstance(resolved, MetricResult)

    def test_a_slice_with_no_columns_is_an_error_not_a_skip(self):
        """Distinct from the numeric case on purpose: a text metric meeting a
        numeric column is ordinary, and a slice with no columns at all means
        the scope produced nothing, which is worth failing on."""
        resolved = resolve_text_column(pl.LazyFrame({}), "m")

        assert isinstance(resolved, MetricResult)
        assert resolved.error is not None

    def test_a_numeric_column_is_refused_without_an_error(self):
        resolved = resolve_text_column(pl.LazyFrame({"c": [1]}), "m")

        assert isinstance(resolved, MetricResult)
        assert resolved.error is None
        assert resolved.value is None

    def test_neither_module_keeps_a_dtype_list_of_its_own(self):
        """The point of the change. Two tuples that happened to agree would
        pass every test above and drift again next week, so neither module
        may hold one -- not even an alias, which is a name a future edit can
        reassign."""
        from heldtospec.metrics import string_checks
        from heldtospec.metrics.validity import strings

        assert TEXT_DTYPES
        for module in (string_checks, strings):
            assert not hasattr(module, "STRING_DTYPES"), (
                f"{module.__name__} still names its own text dtypes"
            )
