import json
import shutil
import tempfile
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import MagicMock, patch

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity
from heldtospec.cli.watch import learn_baselines, run_detection


class TestWatchCLI(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.history_dir = Path(self.test_dir) / "history"
        self.history_dir.mkdir()
        self.baselines_dir = Path(self.test_dir) / "baselines"

        # Patch BaselineStore to use temp dir
        self.patcher = patch("heldtospec.cli.watch.BaselineStore")
        self.MockStore = self.patcher.start()

        # Create a real store instance but pointing to our temp dir
        self.real_store = BaselineStore(storage_path=str(self.baselines_dir))
        # Make the mock return this instance
        self.MockStore.return_value = self.real_store

    def tearDown(self):
        self.patcher.stop()
        shutil.rmtree(self.test_dir)

    def test_learn_baselines(self):
        # Create history files
        data1 = [
            {"dataset": "ds1", "task_name": "t1", "metric": "m1", "value": 10.0},
            {"dataset": "ds1", "task_name": "t1", "metric": "m1", "value": 12.0},
        ]
        data2 = [
            {"dataset": "ds1", "task_name": "t1", "metric": "m1", "value": 11.0},
        ]

        with open(self.history_dir / "run1.json", "w") as f:
            json.dump(data1, f)
        with open(self.history_dir / "run2.json", "w") as f:
            json.dump(data2, f)

        args = MagicMock()
        args.history_dir = str(self.history_dir)
        args.min_samples = 2

        learn_baselines(args)

        # Verify baseline created
        baselines = self.real_store.list_baselines()
        self.assertEqual(len(baselines), 1)
        b = baselines[0]
        self.assertEqual(b.identity.metric_name, "m1")
        self.assertEqual(b.stats.sample_count, 3)
        self.assertAlmostEqual(b.stats.mean, 11.0)

    @patch.object(import_module("heldtospec.cli.main"), "run_pipeline")
    @patch("heldtospec.config.loader.ConfigLoader")
    def test_run_detection_normal(self, MockConfigLoader, mock_run_pipeline):
        # Setup config mock
        mock_loader_instance = MockConfigLoader.return_value
        mock_config = MagicMock()
        mock_config.runtime.health.enabled = False
        mock_loader_instance.load_configs.return_value = mock_config

        # Setup baseline
        identity = MetricIdentity(dataset="ds1", check_name="t1", metric_name="m1")
        # Mean 10, Std 1 -> Z-score for 15 is 5 (Anomaly)
        stats = BaselineStats(
            sample_count=10,
            mean=10.0,
            stddev=1.0,
            min=0,
            max=20,
            median=10,
            q1=9,
            q3=11,
            mad=1,
        )
        baseline = Baseline(identity=identity, stats=stats)
        self.real_store.save(baseline)

        # Mock pipeline run to produce an anomaly
        def side_effect_run_pipeline(cfg, **kwargs):
            import polars as pl

            return (
                pl.DataFrame(
                    [
                        {
                            "dataset": "ds1",
                            "task_name": "t1",
                            "metric": "m1",
                            "value": 15.0,
                            "column": None,
                        }
                    ]
                ),
                0,
                [],
            )

        mock_run_pipeline.side_effect = side_effect_run_pipeline

        args = MagicMock()
        args.config = "config.yaml"
        args.sensitivity = "medium"
        args.algorithm = "zscore"
        args.verbose = False

        # run_detection calls sys.exit(1) if anomaly found
        with self.assertRaises(SystemExit) as cm:
            run_detection(args)

        self.assertEqual(cm.exception.code, 1)

    @patch.object(import_module("heldtospec.cli.main"), "run_pipeline")
    @patch("heldtospec.config.loader.ConfigLoader")
    def test_run_detection_anomaly(self, MockConfigLoader, mock_run_pipeline):
        # Setup config mock
        mock_loader_instance = MockConfigLoader.return_value
        mock_config = MagicMock()
        mock_config.runtime.health.enabled = False
        mock_loader_instance.load_configs.return_value = mock_config

        # Setup baseline
        identity = MetricIdentity(dataset="ds1", check_name="t1", metric_name="m1")
        stats = BaselineStats(
            sample_count=10,
            mean=10.0,
            stddev=1.0,
            min=0,
            max=20,
            median=10,
            q1=9,
            q3=11,
            mad=1,
        )
        baseline = Baseline(identity=identity, stats=stats)
        self.real_store.save(baseline)

        # Mock pipeline run to produce normal value
        def side_effect_run_pipeline(cfg):
            import polars as pl

            return (
                pl.DataFrame(
                    [
                        {
                            "dataset": "ds1",
                            "task": "t1",
                            "metric": "m1",
                            "value": 10.5,
                            "column": None,
                        }
                    ]
                ),
                0,
                [],
            )

        mock_run_pipeline.side_effect = side_effect_run_pipeline

        args = MagicMock()
        args.config = "config.yaml"
        args.sensitivity = "medium"
        args.algorithm = "zscore"
        args.verbose = False

        # run_detection calls sys.exit(0) if no anomaly
        with self.assertRaises(SystemExit) as cm:
            run_detection(args)

        self.assertEqual(cm.exception.code, 0)
