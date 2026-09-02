import polars as pl

from heldtospec.profile.core import profile_table


def test_insights_empty_table():
    df = pl.DataFrame({})
    profile = profile_table(df)
    # generate_insights is called inside profile_table if not minimal
    # but let's verify it works

    assert "Table is empty" in profile.warnings


def test_insights_nulls():
    df = pl.DataFrame(
        {
            "all_null": [None, None, None],
            "some_null": [1, None, 2],
            "no_null": [1, 2, 3],
        }
    )
    profile = profile_table(df)

    assert "Column is completely empty" in profile.columns["all_null"].warnings
    assert "High null percentage: 100.0%" in profile.columns["all_null"].warnings

    # 1/3 is 33% -> High null percentage (>50 is high, >5 is moderate)
    # Wait, 33% is not > 50. It is > 5.
    assert "Moderate null percentage: 33.3%" in profile.columns["some_null"].warnings

    # no_null is unique so it gets a warning about candidate key
    assert "Unique column (candidate key)" in profile.columns["no_null"].warnings
    assert "Unique column (candidate key)" not in profile.columns["some_null"].warnings
    assert "Constant column (single value)" not in profile.columns["all_null"].warnings


def test_insights_constant():
    df = pl.DataFrame({"constant": ["a", "a", "a"], "unique": ["a", "b", "c"]})
    profile = profile_table(df)

    assert "Constant column (single value)" in profile.columns["constant"].warnings
    assert "Unique column (candidate key)" in profile.columns["unique"].warnings


def test_insights_numeric():
    df = pl.DataFrame({"zeros": [0, 0, 0, 1], "constant_num": [1, 1, 1, 1]})
    profile = profile_table(df)

    # 3/4 = 75% zeros
    assert "High zero percentage: 75.0%" in profile.columns["zeros"].warnings
    assert "Constant column (single value)" in profile.columns["constant_num"].warnings


def test_zero_mean_does_not_hide_a_different_median():
    profile = profile_table(pl.DataFrame({"skewed": [-6, 1, 1, 1, 1, 1, 1]}))

    assert (
        "Highly skewed distribution (mean vs median)"
        in profile.columns["skewed"].warnings
    )


def test_zero_mean_and_median_is_not_called_skewed():
    profile = profile_table(pl.DataFrame({"balanced": [-1, 0, 1]}))

    assert (
        "Highly skewed distribution (mean vs median)"
        not in profile.columns["balanced"].warnings
    )


# --- both checks were defeated by nulls, in the same way ---------------------
#
# `zeros` is counted over the *non-null* series (analyzers/numeric.py works on
# `clean`) while the percentage divided by `total_count`, and `distinct_count`
# is `n_unique()`, which counts null as one of the distinct values:
#
#   mostly_null_zeros    -> ['High null percentage: 90.0%']
#   constant_with_nulls  -> ['High null percentage: 95.0%']
#
# Every value present in the first is zero and every value present in the second
# is identical - exactly what a profiler exists to surface.


class TestNullsDoNotHideAConstantColumn:
    @staticmethod
    def _warnings(values):
        import polars as pl

        from heldtospec.profile.core import profile_table

        profile = profile_table(pl.DataFrame({"c": values}))
        return profile.columns["c"].warnings

    def test_a_constant_column_padded_with_nulls_is_flagged(self):
        assert "Constant column (single value)" in self._warnings([5] * 5 + [None] * 95)

    def test_a_constant_column_without_nulls_is_still_flagged(self):
        assert "Constant column (single value)" in self._warnings([7] * 100)

    def test_a_varied_column_is_not_flagged(self):
        """The guard: subtracting the null stratum must not flag everything."""
        assert "Constant column (single value)" not in self._warnings(
            [float(i % 7) for i in range(100)]
        )

    def test_two_values_plus_nulls_is_not_constant(self):
        assert "Constant column (single value)" not in self._warnings(
            [1] * 5 + [2] * 5 + [None] * 90
        )

    def test_an_all_null_column_is_not_called_constant(self):
        """It has no values at all, so "single value" would be a lie."""
        warnings = self._warnings([None] * 50)
        assert "Constant column (single value)" not in warnings
        assert "Column is completely empty" in warnings


class TestTheZeroPercentageUsesTheSamePopulationAsItsNumerator:
    @staticmethod
    def _warnings(values):
        import polars as pl

        from heldtospec.profile.core import profile_table

        return profile_table(pl.DataFrame({"c": values})).columns["c"].warnings

    def test_all_present_values_zero_is_reported_as_one_hundred_percent(self):
        found = [w for w in self._warnings([0.0] * 10 + [None] * 90) if "zero" in w]
        assert found == ["High zero percentage: 100.0%"], found

    def test_a_column_with_no_nulls_is_unchanged(self):
        found = [w for w in self._warnings([0.0] * 60 + [1.0] * 40) if "zero" in w]
        assert found == ["High zero percentage: 60.0%"], found

    def test_a_minority_of_zeros_is_still_silent(self):
        """The guard against warning on every column that contains a zero."""
        assert not [w for w in self._warnings([0.0] * 10 + [1.0] * 90) if "zero" in w]

    def test_an_all_null_numeric_column_does_not_divide_by_zero(self):
        assert not [w for w in self._warnings([None] * 20) if "zero" in w]
