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

        # These asserted the `{metric_name: {params}}` shorthand, which quivra
        # does not accept - so the test passed while every GX migration
        # produced a config that failed to load. ParameterizedMetric requires
        # {name, parameters}. The intent is unchanged: the parameters must
        # carry through.
        check1 = checks[0]
        assert check1["name"] == "column_null_percentage"
        assert check1["parameters"]["max"] == 0.0
        assert check1["parameters"]["column"] == "id"

        check2 = checks[1]
        assert check2["name"] == "row_count"
        assert check2["parameters"]["min"] == 100
        assert check2["parameters"]["max"] == 200

        # And the whole thing must load.
        from quivra.config import RootConfig

        RootConfig.model_validate(config)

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
