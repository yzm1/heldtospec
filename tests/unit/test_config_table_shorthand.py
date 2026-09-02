"""The `table:` shorthand ran its metrics twice and dropped their thresholds.

`RootConfig.merge` builds a fresh `RootConfig` from already-validated tasks, so
`expand_table_shorthands` saw the expansion it had produced on the previous pass
and appended it again - on every load path, not only merges::

    single file  -> ['t', 't_table_checks', 't_table_checks']
    two files    -> ['t', 't_table_checks', 't_table_checks']
    via extends  -> ['t', 't_table_checks', 't_table_checks']

Each table metric was genuinely computed twice (two result rows, two distinct
durations).

The generated task also carried only the metric list, so a gate written beside
`table:` was never applied to the metrics it named. The same check::

    table: shorthand      -> violations = 0
    written out by hand   -> violations = 1
"""

import pathlib

import pytest


@pytest.fixture
def csv(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("v\n1\n2\n3\n", encoding="utf-8")
    return p


def _config(tmp_path: pathlib.Path, csv: pathlib.Path, extra: str = "") -> pathlib.Path:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        f"""sources:
  - name: s
    files: [{{alias: main, path: {csv}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_null_percentage]
    table: [row_count]
{extra}""",
        encoding="utf-8",
    )
    return cfg


class TestTheGeneratedTaskAppearsOnce:
    def test_single_file(self, tmp_path, csv):
        from heldtospec.cli.config_loader import load_configs_from_paths

        names = [
            t.name
            for t in load_configs_from_paths([_config(tmp_path, csv)]).analysis_tasks
        ]
        assert names == ["t", "t_table_checks"], names

    def test_merge_of_two_files(self, tmp_path, csv):
        from heldtospec.cli.config_loader import load_configs_from_paths

        other = tmp_path / "b.yaml"
        other.write_text(
            f"sources:\n  - name: s2\n    files: [{{alias: main, path: {csv}}}]\n",
            encoding="utf-8",
        )
        names = [
            t.name
            for t in load_configs_from_paths(
                [_config(tmp_path, csv), other]
            ).analysis_tasks
        ]
        assert names == ["t", "t_table_checks"], names

    def test_via_extends(self, tmp_path, csv):
        from heldtospec.cli.config_loader import load_configs_from_paths

        _config(tmp_path, csv)
        child = tmp_path / "child.yaml"
        child.write_text("extends: c.yaml\n", encoding="utf-8")
        names = [t.name for t in load_configs_from_paths([child]).analysis_tasks]
        assert names == ["t", "t_table_checks"], names

    def test_the_metric_runs_once(self, tmp_path, csv):
        """Names alone would not catch a task that ran twice."""
        import heldtospec

        result = heldtospec.validate(_config(tmp_path, csv))
        rows = result.results.filter(result.results["metric"] == "row_count")
        assert rows.height == 1, f"row_count produced {rows.height} rows"


class TestThresholdsTravelWithTheMetrics:
    def test_a_threshold_on_a_table_metric_is_enforced(self, tmp_path, csv):
        import heldtospec

        cfg = _config(tmp_path, csv, "    thresholds: {row_count: {min: 100}}\n")
        result = heldtospec.validate(cfg)
        assert len(result.violations) == 1, (
            "a min threshold of 100 against a row count of 3 did not fire"
        )

    def test_it_matches_the_hand_written_equivalent(self, tmp_path, csv):
        """The shorthand must not be a weaker check than writing it out."""
        import heldtospec

        shorthand = heldtospec.validate(
            _config(tmp_path, csv, "    thresholds: {row_count: {min: 100}}\n")
        )
        hand = tmp_path / "hand.yaml"
        hand.write_text(
            f"""sources:
  - name: s
    files: [{{alias: main, path: {csv}}}]
validate:
  - name: t
    dataset: s
    scope: table
    checks: [row_count]
    thresholds: {{row_count: {{min: 100}}}}
""",
            encoding="utf-8",
        )
        assert len(shorthand.violations) == len(heldtospec.validate(hand).violations)
        assert shorthand.exit_code == heldtospec.validate(hand).exit_code

    def test_a_threshold_for_another_metric_stays_with_the_parent(self, tmp_path, csv):
        """Only thresholds naming a `table:` metric move."""
        import heldtospec

        cfg = _config(
            tmp_path, csv, "    thresholds: {column_null_percentage: {max: -1}}\n"
        )
        result = heldtospec.validate(cfg)
        assert len(result.violations) == 1
        assert result.violations[0]["metric"] == "column_null_percentage"


class TestValidatorsAreNotSilent:
    """This class asserted that `validators:` warned and did nothing, marked
    "Documenting the current behaviour, not endorsing it: see the audit note on
    wiring validators into the evaluator." That wiring is now in place
    (`validation.thresholds.apply_validators`, finding 351), so the assertions
    are updated to the behaviour the note was waiting for. The three-row CSV
    fails a `min_value: 100` gate on `row_count`."""

    def test_declaring_validators_now_enforces_them(self, tmp_path, csv):
        import heldtospec

        cfg = _config(
            tmp_path,
            csv,
            "    validators:\n      row_count: {type: min, params: {min_value: 100}}\n",
        )
        result = heldtospec.validate(cfg)

        assert len(result.violations) == 1, (
            "a declared validator gate did not fail a run it should fail"
        )
        violation = result.violations[0]
        assert violation["metric"] == "row_count"
        assert violation["threshold_type"] == "min"
        assert violation["threshold"] == 100

    def test_a_satisfied_validator_leaves_the_run_clean(self, tmp_path, csv):
        import heldtospec

        cfg = _config(
            tmp_path,
            csv,
            "    validators:\n      row_count: {type: min, params: {min_value: 1}}\n",
        )
        assert heldtospec.validate(cfg).violations == []

    def test_nothing_claims_validators_are_unapplied_any_more(
        self, tmp_path, csv, caplog
    ):
        import heldtospec

        cfg = _config(
            tmp_path,
            csv,
            "    validators:\n      row_count: {type: min, params: {min_value: 1}}\n",
        )
        with caplog.at_level("WARNING"):
            heldtospec.validate(cfg)
        assert "NOT applied" not in caplog.text
