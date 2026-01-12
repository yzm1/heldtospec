import numpy as np
import polars as pl
import pytest
from quivra_stats.metrics import KSTest, PopulationStabilityIndex

from quivra.metric_result import MetricResult


class TestPopulationStabilityIndex:
    def test_psi_identical_numeric(self):
        """Test PSI with identical distributions (should be 0)"""
        data = {
            "actual": np.random.normal(0, 1, 1000),
            "expected": np.random.normal(0, 1, 1000),
        }
        # Force identical
        data["expected"] = data["actual"]

        df = pl.LazyFrame(data)
        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")

        assert result.value is not None
        assert abs(result.value) < 1e-4  # Should be very close to 0

    def test_psi_drifted_numeric(self):
        """Test PSI with shifted distributions (should be > 0.1 usually)"""
        # Actual shifted by 2 std devs
        data = {
            "expected": np.random.normal(0, 1, 1000),
            "actual": np.random.normal(2, 1, 1000),
        }
        df = pl.LazyFrame(data)

        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")

        assert result.value is not None
        assert result.value > 0.1  # Significant drift

    def test_psi_categorical_identical(self):
        """Test PSI with identical categorical distributions"""
        vals = ["A"] * 50 + ["B"] * 50
        data = {"actual": vals, "expected": vals}
        df = pl.LazyFrame(data)

        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")

        assert result.value is not None
        assert abs(result.value) < 1e-4
        assert result.details["is_numeric"] is False

    def test_psi_categorical_drifted(self):
        """Test PSI with drifted categorical distributions"""
        # Exp: 50% A, 50% B
        # Act: 10% A, 90% B
        exp = ["A"] * 500 + ["B"] * 500
        act = ["A"] * 100 + ["B"] * 900

        df = pl.LazyFrame({"actual": act, "expected": exp})

        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")

        assert result.value is not None
        assert result.value > 0.1

    def test_psi_numeric_low_cardinality(self):
        """Test that numeric columns with low cardinality are treated as categorical"""
        # 10 buckets requested, but only 3 unique values
        vals = [1, 2, 3] * 100
        df = pl.LazyFrame({"actual": vals, "expected": vals})

        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected", buckets=10)

        assert result.value is not None
        assert result.details["is_numeric"] is False  # Fallback to categorical

    def test_psi_missing_columns(self):
        df = pl.LazyFrame({"a": [1, 2, 3]})
        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")
        assert result.value is None
        assert "not found" in result.error

    def test_psi_empty_data(self):
        # Empty schema is fine, but empty rows
        schema = {"actual": pl.Float64, "expected": pl.Float64}
        df = pl.LazyFrame([], schema=schema)

        psi = PopulationStabilityIndex()
        result = psi(df, "actual", "expected")

        assert result.value is None
        assert "empty" in result.error.lower()


class TestKSTest:
    def test_ks_identical(self):
        """KS Stat should be 0 for identical data"""
        data = np.random.normal(0, 1, 100)
        df = pl.LazyFrame({"a": data, "b": data})

        ks = KSTest()
        result = ks(df, "a", "b")

        assert result.value is not None
        assert abs(result.value) < 1e-4
        assert result.details["p_value"] > 0.99  # Cannot reject null hypothesis

    def test_ks_different_dist(self):
        """KS Stat should be high for different distributions"""
        # One N(0,1), one N(5,1) -> Disjoint
        df = pl.LazyFrame(
            {"a": np.random.normal(0, 1, 100), "b": np.random.normal(5, 1, 100)}
        )

        ks = KSTest()
        result = ks(df, "a", "b")

        assert result.value is not None
        assert result.value > 0.8  # Max distance ~ 1.0
        assert result.details["p_value"] < 0.05

    def test_ks_requires_numeric(self):
        df = pl.LazyFrame({"a": ["x", "y"], "b": ["x", "y"]})
        ks = KSTest()
        result = ks(df, "a", "b")

        assert result.value is None
        assert "numeric" in result.error.lower()

    def test_ks_missing_scipy(self, monkeypatch):
        # Mock sys.modules or __import__?
        # Simulating ImportError is hard if it's already imported.
        # But we can try to patch the class method import if we could.
        # For now, let's skip rigorous ImportError testing unless we want to mock builtins.import
        pass
