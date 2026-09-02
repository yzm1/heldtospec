from heldtospec.migrate.gx.generator import MigrationResult, generate_config
from heldtospec.migrate.gx.parser import GXExpectation, GXSuite


class TestGenerator:
    """These two asserted the defect: one task whose `checks` entries carried
    thresholds inside `parameters`, and a `column` parameter on metrics that
    take none. That config validated and then failed on every single check::

        Metric 'column_null_percentage' does not accept 'column', 'max'.
            It accepts: no parameters.
        Metric 'row_count' does not accept 'min', 'max'.
            It accepts: no parameters.

    The intent is unchanged - both expectations must survive the migration with
    their bounds intact - so the assertions now follow them to where the config
    language actually puts them.
    """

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

        # One column expectation and one table expectation cannot share a task:
        # the first needs `scope: each_column`, the second `scope: table`.
        tasks = {task["name"]: task for task in config["analysis_tasks"]}
        assert set(tasks) == {"test_suite_table", "test_suite_columns"}

        table = tasks["test_suite_table"]
        assert table["scope"] == "table"
        assert table["checks"] == ["row_count"]
        assert table["thresholds"] == {"row_count": {"min": 100, "max": 200}}

        columns = tasks["test_suite_columns"]
        assert columns["scope"] == "each_column"
        assert columns["column_metrics"] == [
            {"cols": ["id"], "metrics": ["column_null_percentage"]}
        ]
        assert columns["column_thresholds"] == {
            "id": {"column_null_percentage": {"max": 0.0}}
        }

        # And the whole thing must load.
        from heldtospec.config import RootConfig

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

        # Only the column expectation mapped, so there is one task and it is
        # the column one - named plainly, with no disambiguating suffix.
        tasks = result.config["analysis_tasks"]
        assert len(tasks) == 1
        assert tasks[0]["name"] == "partial"
        assert tasks[0]["scope"] == "each_column"
        assert tasks[0]["column_metrics"] == [
            {"cols": ["id"], "metrics": ["column_null_percentage"]}
        ]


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
        from heldtospec.migrate.gx.parser import GXExpectation, GXSuite

        return GXSuite(
            name="s",
            meta={},
            expectations=[GXExpectation(t, {"column": "a"}, {}) for t in types],
        )

    def test_an_empty_suite_has_no_success_rate(self):
        from heldtospec.migrate.gx.generator import generate_config

        result = generate_config(self._suite())
        assert result.success_rate is None, (
            f"returned {result.success_rate} for 0 of 0 expectations - "
            "a ratio over an empty denominator"
        )

    def test_a_suite_where_nothing_maps_still_scores_zero_not_none(self):
        """The denominator is non-empty here, so the answer is defined."""
        from heldtospec.migrate.gx.generator import generate_config

        result = generate_config(self._suite("expect_nonsense_a", "expect_nonsense_b"))
        assert result.success_rate == 0.0
        assert len(result.unsupported_specs) == 2

    def test_a_fully_supported_suite_is_unchanged(self):
        """The case that must stay quiet."""
        from heldtospec.migrate.gx.generator import generate_config

        result = generate_config(self._suite("expect_column_values_to_not_be_null"))
        assert result.success_rate == 1.0

    def test_the_denominator_bounds_the_numerator(self):
        """The property, over a mix."""
        from heldtospec.migrate.gx.generator import generate_config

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
                "heldtospec.cli.main",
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
        from heldtospec.config.versioning import CURRENT_CONFIG_VERSION
        from heldtospec.migrate.gx.generator import generate_config
        from heldtospec.migrate.gx.parser import GXSuite

        config = generate_config(GXSuite(name="s", meta={}, expectations=[])).config
        assert config["version"] == str(CURRENT_CONFIG_VERSION)

    def test_the_source_carries_no_hardcoded_version_literal(self):
        """The property: the literal must not reappear."""
        from pathlib import Path

        import heldtospec.migrate.gx.generator as generator

        source = Path(generator.__file__).read_text(encoding="utf-8")
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert '"version": "v0' not in code
        assert "CURRENT_CONFIG_VERSION" in code

    def test_the_generated_config_needs_no_migration(self):
        """The round trip: what the generator writes, the loader accepts as
        current - not something ConfigMigrator has to upgrade first."""
        from heldtospec.config import RootConfig
        from heldtospec.config.versioning import ConfigMigrator
        from heldtospec.migrate.gx.generator import generate_config
        from heldtospec.migrate.gx.parser import GXExpectation, GXSuite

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


class TestAMigratedConfigActuallyRuns:
    """The check the whole migration path is for, and the one nothing did.

    `RootConfig.model_validate` passing is not enough: the config validated and
    then failed on every single check, because thresholds had been merged into
    `parameters` and `column` was passed to metrics that take none::

        $ heldtospec -c migrated.yaml
        ERROR Metric 'column_null_percentage' does not accept 'column', 'max'.
              It accepts: no parameters.
        ERROR Metric 'enum_check' does not accept 'column', 'min'.
        ERROR Metric 'column_mean' does not accept 'column', 'min', 'max'.
        ERROR Metric 'row_count' does not accept 'min', 'max'.
        EXIT CODE: 4
    """

    def _migrate_and_run(self, tmp_path, expectations, frame):
        import json
        import subprocess
        import sys
        from pathlib import Path

        frame.write_csv(tmp_path / "data.csv")
        suite = tmp_path / "suite.json"
        suite.write_text(
            json.dumps({"expectation_suite_name": "s", "expectations": expectations}),
            encoding="utf-8",
        )
        config = tmp_path / "cfg.yaml"
        migrated = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec.cli.main",
                "migrate",
                "gx",
                str(suite),
                "-o",
                str(config),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert migrated.returncode == 0, migrated.stderr[-500:]
        config.write_text(
            config.read_text().replace(
                "REPLACE_WITH_DATA_PATH", str(Path(tmp_path) / "data.csv")
            ),
            encoding="utf-8",
        )
        run = subprocess.run(
            [sys.executable, "-m", "heldtospec.cli.main", "-c", str(config)],
            capture_output=True,
            text=True,
            timeout=600,
        )
        return run, run.stdout + run.stderr

    def test_no_check_is_rejected_by_its_own_metric(self, tmp_path):
        import polars as pl

        run, output = self._migrate_and_run(
            tmp_path,
            [
                {
                    "expectation_type": "expect_column_values_to_not_be_null",
                    "kwargs": {"column": "a", "mostly": 0.9},
                },
                {
                    "expectation_type": "expect_column_values_to_be_in_set",
                    "kwargs": {"column": "b", "value_set": ["x", "y"], "mostly": 0.9},
                },
                {
                    "expectation_type": "expect_column_mean_to_be_between",
                    "kwargs": {"column": "a", "min_value": 1, "max_value": 9},
                },
                {
                    "expectation_type": "expect_table_row_count_to_be_between",
                    "kwargs": {"min_value": 1, "max_value": 100},
                },
            ],
            pl.DataFrame(
                {
                    "a": [1, 2, 3, 4, 5, 6, 7, 8, 9, None],
                    "b": ["x", "x", "y", "y", "x", "y", "x", "y", "x", "y"],
                }
            ),
        )
        assert "does not accept" not in output, output[-900:]
        assert "metric errors" not in output, output[-900:]
        assert run.returncode == 0, output[-900:]

    def test_a_violated_expectation_is_still_caught(self, tmp_path):
        """The thresholds must be live, not merely absent. Column `b` is 80%
        in-set and GX asked for 90%."""
        import polars as pl

        run, output = self._migrate_and_run(
            tmp_path,
            [
                {
                    "expectation_type": "expect_column_values_to_be_in_set",
                    "kwargs": {"column": "b", "value_set": ["x", "y"], "mostly": 0.9},
                }
            ],
            pl.DataFrame({"b": ["x", "x", "y", "z", "x", "y", "x", "y", "z", "x"]}),
        )
        assert "does not accept" not in output, output[-900:]
        assert run.returncode != 0, "an 80% column passed a 90% rule"
        assert "enum_check" in output
