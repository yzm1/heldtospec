import pytest
from quivra.migrate.gx.mappings import ExpectationMapper, QuivraCheckDef

class TestExpectationMapper:
    def test_map_not_null_default(self):
        kwargs = {"column": "id"}
        result = ExpectationMapper.map("expect_column_values_to_not_be_null", kwargs)
        assert result.name == "column_null_percentage"
        assert result.thresholds == {"max": 0.0}

    def test_map_not_null_mostly(self):
        kwargs = {"column": "id", "mostly": 0.9}
        result = ExpectationMapper.map("expect_column_values_to_not_be_null", kwargs)
        assert result.name == "column_null_percentage"
        assert result.thresholds == {"max": pytest.approx(0.1)}

    def test_map_unique(self):
        kwargs = {"column": "id", "mostly": 1.0}
        result = ExpectationMapper.map("expect_column_values_to_be_unique", kwargs)
        assert result.name == "column_uniqueness_percentage"
        assert result.thresholds["min"] == 1.0

    def test_map_between(self):
        kwargs = {
            "column": "age",
            "min_value": 0,
            "max_value": 120,
            "strict_min": True
        }
        result = ExpectationMapper.map("expect_column_values_to_be_between", kwargs)
        assert result.name == "range_check"
        assert result.params["min"] == 0
        assert result.params["max"] == 120
        assert result.params["strict_min"] is True
        assert result.thresholds["min"] == 1.0

    def test_map_row_count(self):
        kwargs = {"min_value": 100, "max_value": 200}
        result = ExpectationMapper.map("expect_table_row_count_to_be_between", kwargs)
        assert result.name == "row_count"
        assert result.thresholds["min"] == 100
        assert result.thresholds["max"] == 200

    def test_map_unsupported(self):
        result = ExpectationMapper.map("expect_something_weird", {})
        assert result is None

    def test_map_aggregates(self):
        kwargs = {"column": "price", "min_value": 10}
        result = ExpectationMapper.map("expect_column_mean_to_be_between", kwargs)
        assert result.name == "column_mean"
        assert result.thresholds["min"] == 10
        assert result.thresholds["max"] is None

