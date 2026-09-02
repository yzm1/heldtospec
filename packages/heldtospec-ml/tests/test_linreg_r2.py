import polars as pl
import pytest
from heldtospec_ml.linreg_r2 import LinRegR2


class TestLinRegR2:
    def test_perfect_linear(self):
        # y = 2x + 1
        df = pl.DataFrame({"x": [1, 2, 3, 4, 5]})
        y = pl.Series("y", [3, 5, 7, 9, 11])

        metric = LinRegR2()
        result = metric(df.lazy(), y)

        assert result.error is None
        assert result.value == pytest.approx(1.0)

    def test_no_relation(self):
        # Random noise
        df = pl.DataFrame({"x": [1, 2, 3, 4, 5]})
        y = pl.Series("y", [10, 2, 5, 8, 1])

        metric = LinRegR2()
        result = metric(df.lazy(), y)

        assert result.error is None
        assert result.value < 0.5  # Should be low

    def test_multiple_features(self):
        # y = x1 + x2
        df = pl.DataFrame({"x1": [1, 2, 3], "x2": [1, 2, 3]})
        y = pl.Series("y", [2, 4, 6])

        metric = LinRegR2()
        result = metric(df.lazy(), y)

        assert result.value == pytest.approx(1.0)

    def test_insufficient_data(self):
        df = pl.DataFrame({"x": [1]})
        y = pl.Series("y", [1])

        metric = LinRegR2()
        result = metric(df.lazy(), y)

        assert result.error is not None
        assert "Insufficient data" in result.error
