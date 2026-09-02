"""Tests for the heldtospec.testing module."""

import random

import polars as pl
import pytest

from heldtospec.metric_result import MetricResult
from heldtospec.testing import (
    TestMetricBuilder,
    assert_dataframe_equals,
    assert_metric_result,
    assert_no_errors,
    create_sample_dataframe,
    create_temp_config,
    create_temp_csv,
    create_temp_json,
    create_temp_parquet,
    generate_categorical_column,
    generate_dataframe_with_nulls,
    generate_date_column,
    generate_null_column,
    generate_numeric_column,
    generate_string_column,
    mock_data_source,
    mock_output_target,
    register_test_metric,
    unregister_test_metric,
)


class TestFixtures:
    """Test fixture generation."""

    def test_create_sample_dataframe_default(self):
        """Test default DataFrame generation."""
        df = create_sample_dataframe(rows=50)
        collected = df.collect()

        assert collected.shape[0] == 50
        assert "id" in collected.columns
        assert "value" in collected.columns
        assert "category" in collected.columns

    def test_create_sample_dataframe_custom_columns(self):
        """Test DataFrame with custom columns."""
        df = create_sample_dataframe(
            rows=100,
            columns={"user_id": "int", "score": "float", "status": "str"},
        )
        collected = df.collect()

        assert collected.shape == (100, 3)
        assert set(collected.columns) == {"user_id", "score", "status"}

    def test_create_sample_dataframe_with_nulls(self):
        """Test DataFrame with null injection."""
        df = create_sample_dataframe(rows=100, nulls=0.2)
        collected = df.collect()

        # Should have approximately 20% nulls across columns
        total_nulls = sum(collected[col].null_count() for col in collected.columns)
        total_cells = collected.shape[0] * collected.shape[1]
        null_ratio = total_nulls / total_cells

        assert 0.1 < null_ratio < 0.3  # Allow some randomness

    def test_create_temp_csv(self, tmp_path):
        """Test CSV file creation."""
        data = {"id": [1, 2, 3], "value": [10.0, 20.0, 30.0]}
        path = create_temp_csv(data, tmp_dir=tmp_path)

        assert path.exists()
        df = pl.read_csv(path)
        assert df.shape == (3, 2)

    def test_create_temp_json(self, tmp_path):
        """Test JSON file creation."""
        data = [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]
        path = create_temp_json(data, tmp_dir=tmp_path)

        assert path.exists()
        import json

        with open(path) as f:
            loaded = json.load(f)
        assert len(loaded) == 2

    def test_create_temp_parquet(self, tmp_path):
        """Test Parquet file creation."""
        data = {"id": [1, 2, 3], "value": [10.0, 20.0, 30.0]}
        path = create_temp_parquet(data, tmp_dir=tmp_path)

        assert path.exists()
        df = pl.read_parquet(path)
        assert df.shape == (3, 2)

    def test_create_temp_config(self, tmp_path):
        """Test config file creation."""
        sources = {"data": {"type": "csv", "path": "data.csv"}}
        tasks = [
            {"name": "validate", "source": "data", "metrics": [{"metric": "row_count"}]}
        ]

        path = create_temp_config(sources=sources, tasks=tasks, tmp_dir=tmp_path)

        assert path.exists()
        from heldtospec.config.loader import ConfigLoader

        config = ConfigLoader().load_configs([path])
        assert config.data_sources[0].name == "data"
        assert config.analysis_tasks[0].data_source_name == "data"
        assert config.analysis_tasks[0].default_metrics == ["row_count"]

    @pytest.mark.parametrize("nulls", [-0.1, 1.1])
    def test_create_sample_dataframe_rejects_invalid_null_fraction(self, nulls):
        with pytest.raises(ValueError, match="between 0.0 and 1.0"):
            create_sample_dataframe(rows=10, nulls=nulls)


class TestAssertions:
    """Test assertion utilities."""

    def test_assert_metric_result_success(self):
        """Test successful metric result assertion."""
        result = MetricResult(value=42.0, details={"count": 5})

        # Should not raise
        assert_metric_result(result, expected_value=42.0)
        assert_metric_result(result, expect_details=True)
        assert_metric_result(result, expect_error=False)

    def test_assert_metric_result_value_mismatch(self):
        """Test metric result assertion with value mismatch."""
        result = MetricResult(value=42.0)

        with pytest.raises(AssertionError, match="Expected value 100"):
            assert_metric_result(result, expected_value=100.0)

    def test_assert_metric_result_with_error(self):
        """Test metric result with error."""
        result = MetricResult(value=None, error="Something went wrong")

        # Should not raise
        assert_metric_result(result, expect_error=True)

        # Should raise
        with pytest.raises(AssertionError, match="Expected no error"):
            assert_metric_result(result, expect_error=False)

    def test_assert_no_errors_metric_result(self):
        """Test no errors assertion for MetricResult."""
        result = MetricResult(value=42.0)
        assert_no_errors(result)  # Should not raise

        result_with_error = MetricResult(value=None, error="Failed")
        with pytest.raises(AssertionError):
            assert_no_errors(result_with_error)

    def test_assert_dataframe_equals(self):
        """Test DataFrame equality assertion."""
        df1 = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
        df2 = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})

        assert_dataframe_equals(df1, df2)  # Should not raise

    def test_assert_dataframe_equals_mismatch(self):
        """Test DataFrame equality with mismatch."""
        df1 = pl.DataFrame({"a": [1, 2, 3]})
        df2 = pl.DataFrame({"a": [1, 2, 4]})  # Different value

        with pytest.raises(AssertionError):
            assert_dataframe_equals(df1, df2)


class TestGenerators:
    """Test data generators."""

    def test_generate_numeric_column_int(self):
        """Test integer column generation."""
        col = generate_numeric_column(
            "test", rows=100, min_val=0, max_val=10, dtype="int", seed=42
        )

        assert col.name == "test"
        assert len(col) == 100
        assert col.dtype == pl.Int64
        assert col.min() >= 0
        assert col.max() <= 10

    def test_generate_numeric_column_float(self):
        """Test float column generation."""
        col = generate_numeric_column(
            "test", rows=100, min_val=0.0, max_val=1.0, dtype="float", seed=42
        )

        assert col.dtype == pl.Float64
        assert col.min() >= 0.0
        assert col.max() <= 1.0

    def test_generate_string_column_categories(self):
        """Test string column with categories."""
        categories = ["A", "B", "C"]
        col = generate_string_column("test", rows=100, categories=categories, seed=42)

        assert len(col) == 100
        unique_values = col.unique().to_list()
        assert all(v in categories for v in unique_values)

    def test_generate_string_column_random(self):
        """Test random string column generation."""
        col = generate_string_column("test", rows=50, length=10, seed=42)

        assert len(col) == 50
        # All strings should have length 10
        assert all(len(s) == 10 for s in col.to_list())

    def test_generate_date_column(self):
        """Test date column generation."""
        from datetime import date

        start = date(2020, 1, 1)
        end = date(2020, 12, 31)
        col = generate_date_column(
            "test", rows=100, start_date=start, end_date=end, seed=42
        )

        assert len(col) == 100
        assert col.min() >= start
        assert col.max() <= end

    def test_generate_categorical_column_uniform(self):
        """Test categorical column with uniform distribution."""
        col = generate_categorical_column(
            "status", rows=1000, categories=["A", "B", "C"], seed=42
        )

        counts = col.value_counts()
        # With uniform distribution, each should be ~333
        for row in counts.iter_rows():
            assert 250 < row[1] < 400  # Allow some variance

    def test_generate_categorical_column_weighted(self):
        """Test categorical column with weighted distribution."""
        col = generate_categorical_column(
            "status",
            rows=1000,
            categories=["active", "inactive"],
            distribution=[0.8, 0.2],  # 80% active, 20% inactive
            seed=42,
        )

        counts = col.value_counts().to_dicts()
        count_dict = {item["status"]: item["count"] for item in counts}

        # Should be approximately 800 active, 200 inactive
        assert 750 < count_dict.get("active", 0) < 850
        assert 150 < count_dict.get("inactive", 0) < 250

    def test_generate_null_column(self):
        """Test null injection."""
        col = pl.Series("test", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        col_with_nulls = generate_null_column(col, null_fraction=0.3, seed=42)

        null_count = col_with_nulls.null_count()
        assert 2 <= null_count <= 4  # ~30% of 10

    def test_generate_dataframe_with_nulls(self):
        """Test DataFrame null injection."""
        df = pl.DataFrame({"a": [1, 2, 3, 4, 5], "b": [10, 20, 30, 40, 50]})

        df_with_nulls = generate_dataframe_with_nulls(
            df,
            null_columns={"a": 0.4},  # 40% nulls in column 'a'
            seed=42,
        )

        assert df_with_nulls["a"].null_count() == 2  # 40% of 5 = 2
        assert df_with_nulls["b"].null_count() == 0  # No nulls in 'b'

    @pytest.mark.parametrize(
        ("generator", "kwargs"),
        [
            (generate_numeric_column, {"rows": -1}),
            (generate_string_column, {"rows": 1, "categories": []}),
            (
                generate_categorical_column,
                {"rows": 1, "categories": ["a", "b"], "distribution": [1.0]},
            ),
            (
                generate_categorical_column,
                {
                    "rows": 1,
                    "categories": ["a", "b"],
                    "distribution": [float("nan"), float("nan")],
                },
            ),
        ],
    )
    def test_generators_reject_invalid_inputs(self, generator, kwargs):
        with pytest.raises(ValueError):
            generator("test", **kwargs)

    def test_seeded_generators_do_not_mutate_global_random_state(self):
        random.seed(8675309)
        expected = random.random()
        random.seed(8675309)

        generate_numeric_column("test", rows=5, seed=42)

        assert random.random() == expected


class TestHelpers:
    """Test helper utilities."""

    def test_register_unregister_metric(self):
        """Test metric registration and unregistration."""

        def my_metric(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=123.0)

        register_test_metric("test_metric_123", my_metric)

        # Check registered
        from heldtospec.registry import _REGISTRY as METRICS_REGISTRY

        assert "test_metric_123" in METRICS_REGISTRY

        # Unregister
        unregister_test_metric("test_metric_123")
        assert "test_metric_123" not in METRICS_REGISTRY

    def test_mock_data_source(self):
        """Test mock data source creation.

        This used `Mock(type="my_source")`, and a `Mock` grows whatever
        attribute you ask it for - so it proved `can_handle` worked against a
        field no real source has. `DataSourceDefinition` is
        `FileSource | DatabaseSource` and neither declares `type`, so against a
        real definition the mock returned False for every input. Using the real
        models is what makes this test able to fail.
        """
        from heldtospec.config.models import FileSource

        test_df = pl.DataFrame({"id": [1, 2, 3], "value": [10, 20, 30]})
        source = mock_data_source("my_source", test_df)

        mine = FileSource(alias="my_source", path="unused.csv")
        theirs = FileSource(alias="other_source", path="unused.csv")

        assert source.can_handle(mine)
        assert not source.can_handle(theirs)

        loaded_df = source.load(mine).collect()
        assert loaded_df.shape == (3, 2)

    def test_mock_output_target(self):
        """Test mock output target creation."""
        captured_results = []

        def capture(result, config):
            captured_results.append((result, config))

        output = mock_output_target("test_output", write_callback=capture)

        # Write some data
        output.write({"passed": True}, {"verbosity": "detailed"})
        output.write({"passed": False}, {"verbosity": "summary"})

        assert len(captured_results) == 2
        assert captured_results[0][0]["passed"] is True
        assert captured_results[1][1]["verbosity"] == "summary"

    def test_test_metric_builder(self):
        """Test TestMetricBuilder."""
        builder = TestMetricBuilder("test_builder_metric")
        builder.returns_value(99.0).with_details({"count": 42})

        metric = builder.build()

        df = pl.LazyFrame({"id": [1, 2, 3]})
        result = metric(df)

        assert result.value == 99.0
        assert result.details["count"] == 42
        assert result.error is None

    def test_test_metric_builder_with_error(self):
        """Test TestMetricBuilder with error."""
        builder = TestMetricBuilder("error_metric")
        builder.with_error("Something failed")

        metric = builder.build()
        result = metric(pl.LazyFrame({"id": [1]}))

        assert result.value is None
        assert result.error == "Something failed"
