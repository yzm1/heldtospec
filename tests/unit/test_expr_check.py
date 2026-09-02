from pathlib import Path

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, ParameterizedMetric
from heldtospec.metrics.validity.constraints import EVALUATION_MODES
from heldtospec.metrics.validity_checks import expr_check


def test_expr_check_boolean_pass():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    # All > 0
    result = expr_check(df, "a > 0", mode="boolean")
    assert result.value == 100.0
    assert result.details["passed"] == 3
    assert result.details["total"] == 3


def test_expr_check_boolean_fail():
    df = pl.LazyFrame({"a": [1, -1, 3]})
    # 2/3 > 0
    result = expr_check(df, "a > 0", mode="boolean")
    assert result.value == pytest.approx(66.666, 0.01)
    assert result.details["passed"] == 2
    assert result.details["total"] == 3


def test_expr_check_scalar():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    # Mean = 2.0
    result = expr_check(df, "AVG(a)", mode="scalar")
    assert result.value == 2.0


def test_expr_check_auto_boolean():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "a > 0")  # Should infer boolean
    assert result.value == 100.0


def test_expr_check_auto_scalar():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "MAX(a)")  # Should infer scalar
    assert result.value == 3.0


def test_expr_check_invalid_expr():
    df = pl.LazyFrame({"a": [1, 2, 3]})
    result = expr_check(df, "invalid syntax")
    assert result.value is None
    assert result.error is not None


def test_config_shorthand():
    task = AnalysisTask.model_validate(
        {"name": "test", "dataset": "ds", "scope": "table", "expr": "a > 0"}
    )

    assert len(task.default_metrics) == 1
    metric = task.default_metrics[0]
    assert isinstance(metric, ParameterizedMetric)
    assert metric.name == "expr_check"
    assert metric.parameters["expression"] == "a > 0"


class TestTheModeParameterIsValidated:
    """`mode` was compared with `==`/`elif` and anything unrecognised fell
    through to the `else: # auto` branch, so a typo silently changed the
    semantics::

        mode='Boolean'  -> ran as auto
        mode='bool'     -> ran as auto
        mode='nonsense' -> ran as auto

    For a boolean expression auto happens to agree with boolean, which is what
    hid it; for a non-boolean one the answer changes.
    """

    FRAME = pl.LazyFrame({"a": [1, 2, 3, 4]})

    def _check(self, **kwargs):
        from heldtospec.metrics.validity.constraints import expr_check

        return expr_check(self.FRAME, expression="a > 2", **kwargs)

    def test_every_declared_mode_is_actually_dispatched(self):
        """A mode in the tuple without a branch silently becomes `auto`.

        The dispatch ends in `else:  # auto`, so membership in
        EVALUATION_MODES is the only thing standing between a new mode and
        the silent fall-through this metric was fixed to prevent -- the
        docstring records that 'bool', 'Boolean' and 'nonsense' once all
        changed the semantics without saying so.

        Adding a name to the constant makes the parametrised test above cover
        it, and it passes, because falling through to `auto` produces a
        perfectly valid result. Only the branch itself is evidence.
        """
        from heldtospec.metrics.validity import constraints

        source = Path(constraints.__file__).read_text()
        for mode in EVALUATION_MODES:
            if mode == "auto":
                continue  # the documented default, and the else branch
            assert f'mode == "{mode}"' in source, (
                f"{mode!r} is in EVALUATION_MODES but has no branch, so it "
                f"falls through to auto"
            )

    @pytest.mark.parametrize("mode", EVALUATION_MODES)
    def test_every_documented_mode_is_accepted(self, mode):
        """Guards the vocabulary against drifting from the parameter docs."""
        assert self._check(mode=mode).error is None

    @pytest.mark.parametrize("mode", ["Boolean", "bool", "BOOLEAN", "nonsense", ""])
    def test_anything_else_is_an_error(self, mode):
        result = self._check(mode=mode)
        assert result.value is None
        assert "Unknown mode" in result.error
        assert "boolean, scalar, auto" in result.error

    def test_the_default_is_still_auto(self):
        assert self._check().value == self._check(mode="auto").value


class TestAutoModeDoesNotGuessOnAOneRowSlice:
    """`auto` decided by `preview.height == 1`, which cannot distinguish an
    aggregation from a plain column when the slice has one row - and it
    guessed scalar::

        one-row frame,   expression 'a'  ->  7      (read as a scalar)
        three-row frame, expression 'a'  ->  error

    The same expression meant different things depending on the row count.

    The comment defending the guess said "checking df length is expensive".
    Measured on a 2M-row Parquet scan, `select(pl.len()).collect()` takes
    0.6ms - less than the `limit(2)` preview the function already ran.
    """

    def _check(self, values, expression, **kwargs):
        from heldtospec.metrics.validity.constraints import expr_check

        return expr_check(pl.LazyFrame({"a": values}), expression=expression, **kwargs)

    def test_the_ambiguous_case_is_named_rather_than_guessed(self):
        result = self._check([7], "a")
        assert result.value is None
        assert "one row" in result.error
        assert "mode='scalar'" in result.error

    def test_an_explicit_mode_resolves_it(self):
        assert self._check([7], "a", mode="scalar").value == 7

    def test_a_boolean_expression_is_never_ambiguous(self):
        """A boolean result means the same thing either way."""
        assert self._check([7], "a > 1").value == 100.0
        assert self._check([7, 8, 9], "a > 100").value == 0.0

    def test_a_real_aggregation_still_infers_scalar(self):
        """The case that must not move."""
        assert self._check([7, 8, 9], "SUM(a)").value == 24

    def test_a_multi_row_non_boolean_column_is_still_refused(self):
        result = self._check([7, 8, 9], "a")
        assert result.value is None
        assert "non-boolean column" in result.error


class TestBooleanModeCountsNullsAgainstYou:
    def test_nulls_land_in_the_denominator(self):
        from heldtospec.metrics.validity.constraints import expr_check

        frame = pl.LazyFrame({"a": [1, None, 3, None]}, schema={"a": pl.Int64})
        result = expr_check(frame, expression="a > 0", mode="boolean")
        assert result.value == 50.0
        assert result.details == {"passed": 2, "total": 4, "null_count": 2}

    def test_a_clean_column_reports_no_nulls(self):
        from heldtospec.metrics.validity.constraints import expr_check

        frame = pl.LazyFrame({"a": [1, 2, 3]})
        result = expr_check(frame, expression="a > 0", mode="boolean")
        assert result.value == 100.0
        assert result.details["null_count"] == 0


class TestNothingToCheckIsAnsweredOneWay:
    """`unique_key_check` returned 100.0 for all-null keys and for an empty
    frame - "perfect uniqueness" about a slice with no keys, which passes a
    `min: 100` gate on nothing - and `None` with only a warning for a missing
    column. Three answers to one question."""

    def _unique(self, frame, columns):
        from heldtospec.metrics.validity.constraints import unique_key_check

        return unique_key_check(frame, columns=columns)

    def test_all_null_keys(self):
        frame = pl.LazyFrame({"k": [None, None]}, schema={"k": pl.String})
        result = self._unique(frame, ["k"])
        assert result.value is None
        assert "nothing to check" in result.error

    def test_an_empty_frame(self):
        frame = pl.LazyFrame({"k": []}, schema={"k": pl.String})
        result = self._unique(frame, ["k"])
        assert result.value is None
        assert "nothing to check" in result.error

    def test_a_missing_column_carries_an_error_not_just_a_warning(self):
        result = self._unique(pl.LazyFrame({"k": [1]}), ["nope"])
        assert result.value is None
        assert "nope" in result.error

    def test_expr_check_agrees_about_an_empty_slice(self):
        from heldtospec.metrics.validity.constraints import expr_check

        frame = pl.LazyFrame({"a": []}, schema={"a": pl.Int64})
        for kwargs in ({"mode": "boolean"}, {}):
            result = expr_check(frame, expression="a > 0", **kwargs)
            assert result.value is None
            assert "No rows to evaluate" in result.error

    def test_real_data_is_unaffected(self):
        """The cases that must not move."""
        assert self._unique(pl.LazyFrame({"k": [1, 2, 3]}), ["k"]).value == 100.0
        assert self._unique(
            pl.LazyFrame({"k": [1, 1, 3]}), ["k"]
        ).value == pytest.approx(66.6667, abs=1e-3)


class TestNoDeprecatedPolarsCallsRemain:
    def test_expr_check_emits_no_deprecation_warning(self):
        """`pl.count()` has warned on every call since Polars 0.20.5. This was
        the last one in the codebase (IC-68)."""
        import warnings

        from heldtospec.metrics.validity.constraints import expr_check

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            expr_check(
                pl.LazyFrame({"a": [1, 2, 3]}), expression="a > 1", mode="boolean"
            )
        deprecations = [
            str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)
        ]
        assert not deprecations, deprecations

    def test_no_source_file_calls_pl_count(self):
        """Stated over the tree, so a new one cannot creep back in."""
        import pathlib

        import heldtospec

        root = pathlib.Path(heldtospec.__file__).parent
        offenders = [
            str(path.relative_to(root))
            for path in root.rglob("*.py")
            for line in path.read_text(encoding="utf-8").splitlines()
            if "pl.count()" in line and not line.lstrip().startswith("#")
        ]
        assert not offenders, offenders
