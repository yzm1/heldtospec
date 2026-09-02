"""The anomaly config must reject typos and honour `min_samples`.

Two defects, both silent:

1. `AnomalyDetectionConfig` and its runtime twin `AnomalyConfig` were the only
   config models in the codebase without `extra="forbid"`. So::

       anomaly_detection:
         sensitivty: high      # missing 'i'
         algorthm: iqr         # missing 'i'

   loaded without complaint and detection ran at medium/zscore. The user gets
   weaker checking than they asked for, and nothing says so.

2. `min_samples` was set, plumbed from the task config into `AnomalyConfig` -
   and read by nobody. `grep -rn min_samples src/` found no consumer in any
   detector. A user asking for `min_samples: 500` still got a verdict from a
   baseline of two runs, which is the false alarm the setting exists to
   suppress.
"""

import pytest


class TestTyposAreRejected:
    def test_config_model_rejects_an_unknown_key(self):
        from pydantic import ValidationError

        from heldtospec.config.anomaly import AnomalyDetectionConfig

        with pytest.raises(ValidationError, match="sensitivty"):
            AnomalyDetectionConfig.model_validate({"sensitivty": "high"})

    def test_runtime_model_rejects_an_unknown_key(self):
        from pydantic import ValidationError

        from heldtospec.anomaly.models import AnomalyConfig

        with pytest.raises(ValidationError, match="algorthm"):
            AnomalyConfig.model_validate({"algorthm": "iqr"})

    def test_a_typo_in_a_real_config_file_is_reported(self, tmp_path):
        """The reachable path: through the YAML loader."""
        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.errors import ConfigError

        (tmp_path / "x.csv").write_text("v\n1\n2\n3\n")
        cfg = tmp_path / "c.yaml"
        cfg.write_text(f"""
sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
    anomaly_detection:
      enabled: true
      sensitivty: high
""")
        with pytest.raises(ConfigError):
            load_configs_from_paths([cfg])

    def test_correct_spelling_still_loads(self, tmp_path):
        from heldtospec.cli.config_loader import load_configs_from_paths

        (tmp_path / "x.csv").write_text("v\n1\n2\n3\n")
        cfg = tmp_path / "c.yaml"
        cfg.write_text(f"""
sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
    anomaly_detection:
      enabled: true
      sensitivity: high
      algorithm: iqr
      min_samples: 3
""")
        task = load_configs_from_paths([cfg]).analysis_tasks[0]
        assert task.anomaly_detection.sensitivity == "high"
        assert task.anomaly_detection.algorithm == "iqr"
        assert task.anomaly_detection.min_samples == 3


class TestMinSamplesIsEnforced:
    def test_zero_is_rejected(self):
        from pydantic import ValidationError

        from heldtospec.config.anomaly import AnomalyDetectionConfig

        with pytest.raises(ValidationError):
            AnomalyDetectionConfig(min_samples=0)

    def test_run_detection_skips_a_baseline_below_min_samples(
        self, tmp_path, monkeypatch
    ):
        """The gate itself, through `run_detection`.

        A wildly deviant value against a 2-sample baseline: reported when
        min_samples allows it, skipped when it does not. If the gate were
        missing both cases would report.
        """
        import argparse

        import polars as pl

        import heldtospec.cli.watch as watch_mod
        from heldtospec.anomaly.baseline import BaselineStore
        from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity

        (tmp_path / "x.csv").write_text("v\n1\n2\n3\n")
        cfg_path = tmp_path / "c.yaml"

        def write_config(min_samples):
            cfg_path.write_text(f"""
sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
    anomaly_detection:
      enabled: true
      min_samples: {min_samples}
""")

        store = BaselineStore(storage_path=str(tmp_path / "baselines"))
        monkeypatch.setattr(watch_mod, "BaselineStore", lambda *a, **k: store)
        identity = MetricIdentity(
            dataset="s", check_name="t", metric_name="row_count", column="v"
        )
        store.save(
            Baseline(
                identity=identity,
                stats=BaselineStats(sample_count=2, mean=100.0, stddev=1.0),
            )
        )

        # The pipeline result the detector will judge: far from the baseline.
        frame = pl.DataFrame(
            {
                "dataset": ["s"],
                "task_name": ["t"],
                "metric": ["row_count"],
                "column": ["v"],
                "value": [9999.0],
            }
        )
        # `import heldtospec.cli.main as m` binds the *function* `main` that
        # heldtospec/cli/__init__.py re-exports, not the module. import_module
        # gets the module itself.
        import importlib

        main_mod = importlib.import_module("heldtospec.cli.main")
        monkeypatch.setattr(main_mod, "run_pipeline", lambda **kw: (frame, 0, []))

        # min_samples=1: the 2-sample baseline clears the gate, so the
        # deviant value is judged and reported.
        write_config(1)
        args = argparse.Namespace(
            config=str(cfg_path),
            sensitivity="medium",
            algorithm="zscore",
            fail_on_anomaly=True,
        )
        with pytest.raises(SystemExit) as exc:
            watch_mod.run_detection(args)
        assert exc.value.code != 0, "expected the anomaly to be reported"

        # min_samples=10: the same value against the same baseline is skipped.
        write_config(10)
        # run_detection always exits; 0 means nothing was reported.
        with pytest.raises(SystemExit) as exc:
            watch_mod.run_detection(args)
        assert exc.value.code == 0, "the thin baseline should have been skipped"
