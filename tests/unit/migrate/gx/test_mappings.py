"""GX `mostly` is a fraction; heldtospec percentage metrics are 0-100.

Every assertion in this file that changed had asserted the defect. `mostly:
0.9` became a threshold of `0.9` or `0.1` against metrics that return::

    column_null_percentage       on 1 null of 10 rows -> 10.0
    column_uniqueness_percentage on 9 unique of 10    -> 90.0
    range_check(min=1, max=9)    on 3 of 4 in range   -> 75.0

so the thresholds were off by a factor of 100 - lenient enough never to fire
where the rule was `min:`, strict enough to fail on any imperfection where it
was `max:`.

Two more that had been asserted as correct:

* `expect_column_values_to_be_in_set` mapped to `allowed_values`, whose own
  docstring says it is a **count** of violating rows thresholded `max: 0`. The
  mapping asked for `min: mostly` on it, so the check failed on clean data and
  passed on dirty. `enum_check` is the percentage-shaped sibling and is what
  the expectation means.
* `strict_min` / `strict_max` were passed through as `range_check` parameters.
  `range_check` declares only `min` and `max`, so at run time:
  `Metric 'range_check' does not accept 'strict_min'`.

And `column` was written into `params`, which is where the whole migration came
apart - see test_generator.py.
"""

import pytest

from heldtospec.migrate.gx.mappings import ExpectationMapper


class TestMostlyIsScaledToAPercentage:
    def test_the_default_mostly_allows_no_nulls(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "id"}
        )
        assert result.name == "column_null_percentage"
        assert result.thresholds == {"max": 0.0}

    def test_mostly_0_9_allows_ten_percent_nulls_not_zero_point_one(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "id", "mostly": 0.9}
        )
        assert result.thresholds["max"] == pytest.approx(10.0), (
            "0.1 would fail on any column with a single null in ten"
        )

    def test_be_null_is_the_mirror_image(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_be_null", {"column": "id", "mostly": 0.9}
        )
        assert result.name == "column_null_percentage"
        assert result.thresholds["min"] == pytest.approx(90.0)

    def test_unique_scales_too(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_be_unique", {"column": "id", "mostly": 1.0}
        )
        assert result.name == "column_uniqueness_percentage"
        assert result.thresholds["min"] == 100.0

    def test_the_scaled_threshold_matches_what_the_metric_returns(self):
        """The property, checked against the metric itself rather than a number
        copied from the mapping."""
        import polars as pl

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        # 9 of 10 non-null: GX `mostly: 0.9` is exactly satisfied.
        frame = pl.DataFrame({"a": [1, 2, 3, 4, 5, 6, 7, 8, 9, None]}).lazy()
        measured = get_all_metrics()["column_null_percentage"](frame).value
        rule = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "a", "mostly": 0.9}
        ).thresholds
        assert measured == pytest.approx(rule["max"]), (
            f"metric says {measured}, threshold says {rule['max']} - different units"
        )


class TestInSetUsesThePercentageMetric:
    def test_it_maps_to_enum_check_not_allowed_values(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_be_in_set",
            {"column": "b", "value_set": ["x", "y"], "mostly": 0.9},
        )
        assert result.name == "enum_check"
        assert result.params == {"allowed": ["x", "y"]}
        assert result.thresholds == {"min": pytest.approx(90.0)}

    def test_allowed_values_is_a_count_which_is_why_it_is_not_used(self):
        """Pinning the sibling's contract so the two cannot drift apart."""
        import polars as pl

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        metrics = get_all_metrics()
        frame = pl.DataFrame({"a": ["x", "x", "y", "z"]}).lazy()
        assert metrics["allowed_values"](frame, values=["x", "y"]).value == 1
        assert metrics["enum_check"](frame, allowed=["x", "y"]).value == 75.0


class TestRangeCheckEmitsOnlyDeclaredParameters:
    def test_strictness_is_dropped_rather_than_passed_through(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_be_between",
            {"column": "age", "min_value": 0, "max_value": 120, "strict_min": True},
        )
        assert result.name == "range_check"
        assert result.params == {"min": 0, "max": 120}
        assert result.thresholds["min"] == 100.0

    def test_a_one_sided_range_gets_an_infinite_bound(self):
        """`range_check` requires both; None would reach Polars as a comparison
        against null."""
        result = ExpectationMapper.map(
            "expect_column_values_to_be_between", {"column": "age", "min_value": 18}
        )
        assert result.params["min"] == 18
        assert result.params["max"] == float("inf")

    def test_every_emitted_parameter_is_one_the_metric_declares(self):
        """The property, over every mapping in the registry."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics, get_metric_metadata

        discover_and_load_all_metrics()
        registry = get_all_metrics()
        samples = {
            "expect_column_values_to_not_be_null": {"column": "a", "mostly": 0.9},
            "expect_column_values_to_be_null": {"column": "a", "mostly": 0.9},
            "expect_column_values_to_be_unique": {"column": "a", "mostly": 0.9},
            "expect_column_values_to_match_regex": {
                "column": "a",
                "regex": "^x",
                "mostly": 0.9,
            },
            "expect_column_values_to_not_match_regex": {
                "column": "a",
                "regex": "^x",
            },
            "expect_column_values_to_be_in_set": {
                "column": "a",
                "value_set": ["x"],
                "mostly": 0.9,
            },
            "expect_column_values_to_be_between": {
                "column": "a",
                "min_value": 1,
                "max_value": 9,
            },
            "expect_table_row_count_to_be_between": {"min_value": 1, "max_value": 9},
            "expect_table_row_count_to_equal": {"value": 5},
            "expect_column_mean_to_be_between": {"column": "a", "min_value": 1},
            "expect_column_median_to_be_between": {"column": "a", "min_value": 1},
            "expect_column_min_to_be_between": {"column": "a", "min_value": 1},
            "expect_column_max_to_be_between": {"column": "a", "min_value": 1},
            "expect_column_sum_to_be_between": {"column": "a", "min_value": 1},
        }
        # Guard: every registered mapping must be exercised here.
        assert set(samples) == set(ExpectationMapper.get_supported_expectations())

        problems = []
        for expectation, kwargs in samples.items():
            check = ExpectationMapper.map(expectation, kwargs)
            if check is None:
                problems.append(f"{expectation}: mapped to nothing")
                continue
            if check.name not in registry:
                problems.append(
                    f"{expectation}: metric '{check.name}' is not registered"
                )
                continue
            declared = set((get_metric_metadata(check.name).parameters or {}).keys())
            undeclared = sorted(set(check.params) - declared)
            if undeclared:
                problems.append(f"{expectation}: {check.name} rejects {undeclared}")
        assert not problems, problems


class TestTheColumnIsNotAMetricParameter:
    def test_the_column_is_carried_separately(self):
        result = ExpectationMapper.map(
            "expect_column_values_to_not_be_null", {"column": "id"}
        )
        assert result.column == "id"
        assert "column" not in result.params

    def test_a_table_level_expectation_has_no_column(self):
        result = ExpectationMapper.map(
            "expect_table_row_count_to_be_between", {"min_value": 1}
        )
        assert result.column is None


class TestUnchanged:
    """The cases that must stay quiet - row counts are absolute, not
    percentages, so no scaling applies to them."""

    def test_map_row_count(self):
        result = ExpectationMapper.map(
            "expect_table_row_count_to_be_between",
            {"min_value": 100, "max_value": 200},
        )
        assert result.name == "row_count"
        assert result.thresholds == {"min": 100, "max": 200}

    def test_map_unsupported(self):
        assert ExpectationMapper.map("expect_something_weird", {}) is None

    def test_an_aggregate_omits_the_bound_gx_did_not_give(self):
        """`{"max": None}` reached check_thresholds as a rule with no value."""
        result = ExpectationMapper.map(
            "expect_column_mean_to_be_between", {"column": "price", "min_value": 10}
        )
        assert result.name == "column_mean"
        assert result.thresholds == {"min": 10}

    def test_row_count_to_equal_without_a_value_is_skipped(self):
        """`{"min": None, "max": None}` is a check that can never fail."""
        assert ExpectationMapper.map("expect_table_row_count_to_equal", {}) is None
