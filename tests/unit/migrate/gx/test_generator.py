import pytest

from quivra.migrate.gx.generator import MigrationResult, generate_config
from quivra.migrate.gx.parser import GXExpectation, GXSuite


class TestGenerator:
    def test_generate_simple_config(self):
        suite = GXSuite(
            name="test_suite",
            meta={},
            expectations=[
                GXExpectation(
                    type="expect_column_values_to_not_be_null",
                    kwargs={"column": "id", "mostly": 1.0},
                    meta={},
                ),
                GXExpectation(
                    type="expect_table_row_count_to_be_between",
                    kwargs={"min_value": 100, "max_value": 200},
                    meta={},
                ),
            ],
        )

        result = generate_config(suite, source_name="my_source", file_path="data.csv")

        assert isinstance(result, MigrationResult)
        assert result.success_rate == 1.0
        assert len(result.supported_specs) == 2
        assert len(result.unsupported_specs) == 0

        config = result.config
        assert config["version"] == "v0.2"
        assert len(config["data_sources"]) == 1
        assert config["data_sources"][0]["name"] == "my_source"
        assert config["data_sources"][0]["files"][0]["path"] == "data.csv"

        assert len(config["analysis_tasks"]) == 1
        task = config["analysis_tasks"][0]
        assert task["name"] == "test_suite"
        assert task["dataset"] == "my_source"

        checks = task["checks"]
        assert len(checks) == 2

        # Check 1: Null check
        check1 = checks[0]
        assert "column_null_percentage" in check1
        assert check1["column_null_percentage"]["max"] == 0.0
        assert check1["column_null_percentage"]["column"] == "id"

        # Check 2: Row count
        check2 = checks[1]
        assert "row_count" in check2
        assert check2["row_count"]["min"] == 100
        assert check2["row_count"]["max"] == 200

    def test_generate_with_unsupported(self):
        suite = GXSuite(
            name="partial",
            meta={},
            expectations=[
                GXExpectation(
                    "expect_column_values_to_not_be_null", {"column": "id"}, {}
                ),
                GXExpectation("expect_something_weird", {}, {}),
            ],
        )

        result = generate_config(suite)
        assert result.success_rate == 0.5
        assert len(result.unsupported_specs) == 1
        assert result.unsupported_specs[0].type == "expect_something_weird"

        checks = result.config["analysis_tasks"][0]["checks"]
        assert len(checks) == 1
