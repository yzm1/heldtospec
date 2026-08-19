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


class TestSuccessRateOverAnEmptySuite:
    """`success_rate` used to answer 1.0 for a suite with no expectations,
    above a comment that asked the question and picked the flattering answer::

        return 1.0  # Empty is 100% successful? Or 0? Let's say 1.0 because
                    # nothing failed.

    End to end that printed::

        Supported Expectations     0
        Unsupported Expectations   0
        Success Rate           100.0%

    and wrote a config containing `checks: []`. Nothing failed, but nothing
    succeeded either - a ratio over an empty denominator, and 100% is the one
    answer that cannot be right.
    """

    def _suite(self, *types):
        from quivra.migrate.gx.parser import GXExpectation, GXSuite

        return GXSuite(
            name="s",
            meta={},
            expectations=[GXExpectation(t, {"column": "a"}, {}) for t in types],
        )

    def test_an_empty_suite_has_no_success_rate(self):
        from quivra.migrate.gx.generator import generate_config

        result = generate_config(self._suite())
        assert result.success_rate is None, (
            f"returned {result.success_rate} for 0 of 0 expectations - "
            "a ratio over an empty denominator"
        )

    def test_a_suite_where_nothing_maps_still_scores_zero_not_none(self):
        """The denominator is non-empty here, so the answer is defined."""
        from quivra.migrate.gx.generator import generate_config

        result = generate_config(self._suite("expect_nonsense_a", "expect_nonsense_b"))
        assert result.success_rate == 0.0
        assert len(result.unsupported_specs) == 2

    def test_a_fully_supported_suite_is_unchanged(self):
        """The case that must stay quiet."""
        from quivra.migrate.gx.generator import generate_config

        result = generate_config(self._suite("expect_column_values_to_not_be_null"))
        assert result.success_rate == 1.0

    def test_the_denominator_bounds_the_numerator(self):
        """The property, over a mix."""
        from quivra.migrate.gx.generator import generate_config

        result = generate_config(
            self._suite(
                "expect_column_values_to_not_be_null",
                "expect_column_values_to_be_unique",
                "expect_nonsense_a",
            )
        )
        total = len(result.supported_specs) + len(result.unsupported_specs)
        assert total == 3
        assert 0.0 <= result.success_rate <= 1.0
        assert result.success_rate == len(result.supported_specs) / total

    def test_the_cli_renders_none_rather_than_formatting_it(self, tmp_path):
        """`f"{None:.1%}"` raises, so the consumer had to change with it."""
        import json
        import subprocess
        import sys

        suite = tmp_path / "empty.json"
        suite.write_text(
            json.dumps({"expectation_suite_name": "empty", "expectations": []}),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra.cli.main",
                "migrate",
                "gx",
                str(suite),
                "-o",
                str(tmp_path / "out.yaml"),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        combined = result.stdout + result.stderr
        assert result.returncode == 0, combined[-500:]
        assert "100.0%" not in combined, combined[-500:]
        assert "n/a" in combined, combined[-500:]


class TestTheConfigVersionIsDerivedNotHardcoded:
    """`"version": "v0.2"` was a second copy of a literal that
    `config/versioning.py` owns. That file carries a comment about a hardcoded
    `0.3` which had *already* drifted from `CURRENT_CONFIG_VERSION` once, so
    this is the same hazard in a second place rather than a hypothetical."""

    def test_the_generated_version_matches_the_schema_constant(self):
        from quivra.config.versioning import CURRENT_CONFIG_VERSION
        from quivra.migrate.gx.generator import generate_config
        from quivra.migrate.gx.parser import GXSuite

        config = generate_config(GXSuite(name="s", meta={}, expectations=[])).config
        assert config["version"] == str(CURRENT_CONFIG_VERSION)

    def test_the_source_carries_no_hardcoded_version_literal(self):
        """The property: the literal must not reappear."""
        from pathlib import Path

        import quivra.migrate.gx.generator as generator

        source = Path(generator.__file__).read_text(encoding="utf-8")
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert '"version": "v0' not in code
        assert "CURRENT_CONFIG_VERSION" in code

    def test_the_generated_config_needs_no_migration(self):
        """The round trip: what the generator writes, the loader accepts as
        current - not something ConfigMigrator has to upgrade first."""
        from quivra.config import RootConfig
        from quivra.config.versioning import ConfigMigrator
        from quivra.migrate.gx.generator import generate_config
        from quivra.migrate.gx.parser import GXExpectation, GXSuite

        suite = GXSuite(
            name="s",
            meta={},
            expectations=[
                GXExpectation(
                    "expect_column_values_to_not_be_null", {"column": "a"}, {}
                )
            ],
        )
        config = generate_config(suite).config
        migrator = ConfigMigrator()
        assert migrator.detect_version(config) == migrator.target_version
        RootConfig.model_validate(config)
