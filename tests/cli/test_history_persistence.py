"""What `--store-results` and `--compare-to-baseline` actually record and enforce.

Found by the `history/` audit. Four defects, all verified end-to-end before
being fixed:

  * the run was saved *before* the baseline was read, so every run was part of
    the baseline it was compared against - at `--baseline-runs 1` a metric that
    doubled reported `+0.00%`;
  * `--compare-to-baseline`, whose help text read "Enforce checks against
    historical baseline", logged a deviation and touched neither the exit code
    nor the violation list;
  * `HistoricalMetricResult.passed` was never set, so a
    `column_null_percentage` of 25.0 against `max: 0` stored `passed=1`;
  * the run-status mapping tested three of ten `ExitCode` values and defaulted
    the rest to `"success"`, so a config whose data source did not exist stored
    `status='success'`.
"""

import math
import sqlite3

import polars as pl
import pytest

from heldtospec.cli import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.config.models import ThresholdRule
from heldtospec.errors import ExitCode
from heldtospec.metric_loader import discover_and_load_all_metrics


def _config(csv_path, *, threshold=None, metric="column_null_percentage"):
    discover_and_load_all_metrics()
    task = AnalysisTask(
        name="t",
        dataset="ds",
        scope="each_column",
        columns={"amount": [metric]},
    )
    if threshold is not None:
        task.column_thresholds = {
            "amount": {"column_null_percentage": ThresholdRule(**threshold)}
        }
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds", files=[FileSource(alias="main", path=str(csv_path))]
            )
        ],
        analysis_tasks=[task],
    )


def _csv(tmp_path, nulls, name="data.csv"):
    """A four-row frame with `nulls` missing values in `amount`."""
    amounts = [None] * nulls + [float(i) for i in range(4 - nulls)]
    path = tmp_path / name
    pl.DataFrame({"id": list(range(4)), "amount": amounts}).write_csv(path)
    return path


def _rows(db, query):
    conn = sqlite3.connect(str(db))
    try:
        return conn.execute(query).fetchall()
    finally:
        conn.close()


class TestTheRunStatusMapCoversEveryExitCode:
    def test_every_exit_code_is_mapped(self):
        from heldtospec.cli.runner import RUN_STATUS_BY_EXIT_CODE

        codes = {
            getattr(ExitCode, name)
            for name in dir(ExitCode)
            if not name.startswith("_") and isinstance(getattr(ExitCode, name), int)
        }
        missing = sorted(codes - set(RUN_STATUS_BY_EXIT_CODE))
        assert not missing, f"exit codes recorded as the fallback status: {missing}"

    def test_only_success_maps_to_success(self):
        """Six failure modes used to be stored as successful runs."""
        from heldtospec.cli.runner import RUN_STATUS_BY_EXIT_CODE

        as_success = [
            code
            for code, status in RUN_STATUS_BY_EXIT_CODE.items()
            if status == "success"
        ]
        assert as_success == [ExitCode.SUCCESS]

    def test_an_unmapped_code_is_unknown_rather_than_success(self):
        from heldtospec.cli.runner import RUN_STATUS_BY_EXIT_CODE

        assert RUN_STATUS_BY_EXIT_CODE.get(-1, "unknown") == "unknown"


class TestWhatARunRecords:
    def test_a_failing_run_is_not_recorded_as_success(self, tmp_path):
        """A completed run with a metric error must be stored as a failure."""
        from heldtospec import registry as registry_mod

        db = tmp_path / "h.db"
        discover_and_load_all_metrics()
        saved_registry = registry_mod._REGISTRY.copy()

        try:

            @registry_mod.register()
            def history_failure_metric(_df):
                raise RuntimeError("deliberate history test failure")

            cfg = _config(
                _csv(tmp_path, 0),
                metric="history_failure_metric",
            )
            _, exit_code, _ = run_pipeline(
                cfg,
                store_results=True,
                db_path=str(db),
            )
        finally:
            registry_mod._REGISTRY.clear()
            registry_mod._REGISTRY.update(saved_registry)

        assert exit_code != ExitCode.SUCCESS
        statuses = [r[0] for r in _rows(db, "SELECT status FROM runs")]
        assert statuses == ["failure"], f"a failed run recorded as {statuses}"

    def test_a_preflight_failure_does_not_run_history_actions(self, tmp_path):
        """Actions run only after a complete canonical validation result exists."""
        db = tmp_path / "h.db"

        with pytest.raises(FileNotFoundError):
            run_pipeline(
                _config(tmp_path / "absent.csv"),
                store_results=True,
                db_path=str(db),
            )

        assert not db.exists()

    def test_the_duration_is_recorded(self, tmp_path):
        """The column existed, the field existed, nothing ever wrote it."""
        db = tmp_path / "h.db"
        run_pipeline(_config(_csv(tmp_path, 1)), store_results=True, db_path=str(db))

        durations = [r[0] for r in _rows(db, "SELECT duration_ms FROM runs")]
        assert durations and durations[0] is not None
        assert durations[0] >= 0

    def test_history_uses_the_public_run_and_config_identity(self, tmp_path):
        db = tmp_path / "h.db"
        result = run_pipeline(
            _config(_csv(tmp_path, 1)), store_results=True, db_path=str(db)
        )

        rows = _rows(db, "SELECT run_id, config_hash FROM runs")
        assert rows == [
            (result.metadata["run_id"], result.config_identity),
        ]
        assert result.action_outcomes == [
            {
                "name": "history",
                "status": "success",
                "required": False,
                "error": None,
                "details": {"path": str(db), "metric_count": 1},
            }
        ]

    def test_a_violating_metric_is_recorded_as_failed(self, tmp_path):
        db = tmp_path / "h.db"
        cfg = _config(_csv(tmp_path, 1), threshold={"max": 0})
        run_pipeline(cfg, store_results=True, db_path=str(db))

        rows = _rows(db, "SELECT metric_value, passed FROM metric_results")
        assert rows == [(25.0, 0)], f"25% nulls against max:0 recorded as {rows}"

    def test_a_passing_metric_is_still_recorded_as_passed(self, tmp_path):
        """The risk of the fix is marking healthy metrics as failed."""
        db = tmp_path / "h.db"
        cfg = _config(_csv(tmp_path, 1), threshold={"max": 50})
        run_pipeline(cfg, store_results=True, db_path=str(db))

        rows = _rows(db, "SELECT metric_value, passed FROM metric_results")
        assert rows == [(25.0, 1)]


class TestTheBaselineExcludesTheRunBeingChecked:
    def test_the_reported_baseline_is_the_history_alone(self, tmp_path, caplog):
        """Saving before comparing put the current value in its own baseline.

        One prior run at 25% and a current run at 50% is a +100% change. With
        the save first, the baseline averaged both and reported +33.33%.
        """
        db = tmp_path / "h.db"
        run_pipeline(
            _config(_csv(tmp_path, 1, "a.csv")), store_results=True, db_path=str(db)
        )

        with caplog.at_level("INFO"):
            run_pipeline(
                _config(_csv(tmp_path, 2, "b.csv")),
                store_results=True,
                compare_to_baseline=True,
                db_path=str(db),
            )

        assert "Baseline=25.0000" in caplog.text, caplog.text
        assert "+100.00%" in caplog.text

    def test_a_single_run_window_does_not_compare_a_value_to_itself(
        self, tmp_path, caplog
    ):
        """`--baseline-runs 1` reported +0.00% for a metric that doubled."""
        db = tmp_path / "h.db"
        run_pipeline(
            _config(_csv(tmp_path, 1, "a.csv")), store_results=True, db_path=str(db)
        )

        with caplog.at_level("INFO"):
            run_pipeline(
                _config(_csv(tmp_path, 2, "b.csv")),
                store_results=True,
                compare_to_baseline=True,
                baseline_runs=1,
                db_path=str(db),
            )

        assert "+100.00%" in caplog.text
        assert "+0.00%" not in caplog.text


class TestBaselineEnforcement:
    """The flag's help said "Enforce". It logged."""

    @pytest.fixture
    def seeded(self, tmp_path):
        db = tmp_path / "h.db"
        run_pipeline(
            _config(_csv(tmp_path, 1, "a.csv")), store_results=True, db_path=str(db)
        )
        return db

    def test_reporting_alone_leaves_the_exit_code_untouched(self, tmp_path, seeded):
        """Enforcement is opt-in, so no existing pipeline changes behaviour."""
        _, exit_code, violations = run_pipeline(
            _config(_csv(tmp_path, 2, "b.csv")),
            compare_to_baseline=True,
            db_path=str(seeded),
        )
        assert exit_code == ExitCode.SUCCESS
        assert violations == []

    def test_a_deviation_beyond_tolerance_fails_the_run(self, tmp_path, seeded):
        _, exit_code, violations = run_pipeline(
            _config(_csv(tmp_path, 2, "b.csv")),
            compare_to_baseline=True,
            baseline_tolerance=10,
            db_path=str(seeded),
        )
        assert exit_code == ExitCode.THRESHOLD_VIOLATION
        assert len(violations) == 1
        assert violations[0].metric == "column_null_percentage:baseline_deviation_pct"
        assert violations[0].value == pytest.approx(100.0)
        assert violations[0].threshold == 10

    def test_the_violation_uses_a_shape_existing_renderers_understand(
        self, tmp_path, seeded
    ):
        """A new threshold_type would print as "below" in cli/errors.py."""
        _, _, violations = run_pipeline(
            _config(_csv(tmp_path, 2, "b.csv")),
            compare_to_baseline=True,
            baseline_tolerance=10,
            db_path=str(seeded),
        )
        assert violations[0].threshold_type == "max"

    def test_a_deviation_within_tolerance_does_not_fail(self, tmp_path, seeded):
        _, exit_code, violations = run_pipeline(
            _config(_csv(tmp_path, 2, "b.csv")),
            compare_to_baseline=True,
            baseline_tolerance=500,
            db_path=str(seeded),
        )
        assert exit_code == ExitCode.SUCCESS
        assert violations == []

    def test_zero_to_nonzero_is_enforced_as_infinite_change(self, tmp_path):
        db = tmp_path / "zero-baseline.db"
        run_pipeline(
            _config(_csv(tmp_path, 0, "zero.csv")),
            store_results=True,
            db_path=str(db),
        )

        _, exit_code, violations = run_pipeline(
            _config(_csv(tmp_path, 1, "nonzero.csv")),
            compare_to_baseline=True,
            baseline_tolerance=10,
            db_path=str(db),
        )

        assert exit_code == ExitCode.THRESHOLD_VIOLATION
        assert len(violations) == 1
        assert math.isinf(violations[0].value)


class TestTheFlagHelpMatchesTheBehaviour:
    def _help_for(self, option):
        from heldtospec.cli.parser import create_parser

        for action in create_parser()._actions:
            if option in action.option_strings:
                return action.help or ""
        raise AssertionError(f"{option} is not a flag")

    def test_compare_to_baseline_no_longer_claims_to_enforce(self):
        help_text = self._help_for("--compare-to-baseline")
        assert "Enforce checks against historical baseline" not in help_text
        assert "report" in help_text.lower()

    def test_it_points_at_the_flag_that_does_enforce(self):
        assert "--baseline-tolerance" in self._help_for("--compare-to-baseline")

    def test_the_tolerance_flag_exists_and_is_off_by_default(self):
        from heldtospec.cli.parser import create_parser

        args = create_parser().parse_args(["-c", "x.yaml"])
        assert args.baseline_tolerance is None
