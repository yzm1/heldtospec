import json
import shutil
import stat
import tempfile
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import MagicMock, patch

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity
from heldtospec.cli.watch import run_detection


def _describe_tree(root: str) -> str:
    """Describe what actually exists at `root`, for the intermittent
    NotADirectoryError this module hits under a full-suite run."""
    import os

    lines = [f"root={root!r}"]
    try:
        st = os.lstat(root)
        kind = (
            "dir"
            if stat.S_ISDIR(st.st_mode)
            else "file"
            if stat.S_ISREG(st.st_mode)
            else "link"
            if stat.S_ISLNK(st.st_mode)
            else oct(st.st_mode)
        )
        lines.append(f"  root is a {kind} (mode={oct(st.st_mode)}, size={st.st_size})")
        if kind == "dir":
            for name in sorted(os.listdir(root)):
                est = os.lstat(os.path.join(root, name))
                lines.append(f"    {name}: mode={oct(est.st_mode)} size={est.st_size}")
    except OSError as exc:
        lines.append(f"  lstat failed: {exc}")
    return "\n".join(lines)


class TestWatchConfig(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.history_dir = Path(self.test_dir) / "history"
        self.history_dir.mkdir()
        self.baselines_dir = Path(self.test_dir) / "baselines"
        self.baselines_dir.mkdir()  # Create the baselines directory
        # See _describe_tree: this class fails intermittently (roughly 1 run in
        # 9, full-suite only, never in isolation) with
        #   NotADirectoryError: [Errno 20] Not a directory: '<tmpdir>/baselines'
        # which means something under the temp root stopped being a directory.
        # Confirm the ground state so the next occurrence says which of the two
        # possible causes it is rather than only that it happened.
        assert Path(self.test_dir).is_dir(), _describe_tree(self.test_dir)
        assert self.baselines_dir.is_dir(), _describe_tree(self.test_dir)

        # Patch BaselineStore to use temp dir
        self.patcher = patch("heldtospec.cli.watch.BaselineStore")
        self.MockStore = self.patcher.start()

        # Create a real store instance but pointing to our temp dir
        self.real_store = BaselineStore(storage_path=str(self.baselines_dir))
        # Make the mock return this instance
        self.MockStore.return_value = self.real_store

    def tearDown(self):
        self.patcher.stop()
        try:
            shutil.rmtree(self.test_dir)
        except NotADirectoryError as exc:
            raise AssertionError(
                f"temp tree stopped being a tree: {exc}\n{_describe_tree(self.test_dir)}"
            ) from exc

    @patch.object(import_module("heldtospec.cli.main"), "run_pipeline")
    @patch("heldtospec.config.loader.ConfigLoader")
    def test_run_detection_config_override(self, MockConfigLoader, mock_run_pipeline):
        # Setup baseline
        identity = MetricIdentity(dataset="ds1", check_name="t1", metric_name="m1")
        # Mean 10, Std 1.
        # Value 12.5 is Z=2.5.
        # Default sensitivity "medium" (threshold 2.0) -> Anomaly
        # Config sensitivity "low" (threshold 3.0) -> Normal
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

        # Mock Config
        mock_loader = MockConfigLoader.return_value
        mock_config = MagicMock()
        mock_task = MagicMock()
        mock_task.name = "t1"
        # Ensure anomaly_detection is not None
        mock_task.anomaly_detection = MagicMock()
        mock_task.anomaly_detection.enabled = True
        mock_task.anomaly_detection.sensitivity = "low"  # Should override CLI "medium"
        mock_task.anomaly_detection.algorithm = "zscore"
        mock_task.anomaly_detection.min_samples = 10
        mock_config.analysis_tasks = [mock_task]
        mock_loader.load_configs.return_value = mock_config

        # Mock pipeline run
        def side_effect_run_pipeline(cfg, **kwargs):
            import polars as pl

            with open(args.output_file, "w") as f:
                json.dump(
                    [
                        {
                            "dataset": "ds1",
                            "task_name": "t1",
                            "metric": "m1",
                            "value": 12.5,
                        }
                    ],
                    f,
                )
            return (
                pl.DataFrame(
                    [
                        {
                            "dataset": "ds1",
                            "task_name": "t1",
                            "metric": "m1",
                            "value": 12.5,
                        }
                    ]
                ),
                0,
                [],
            )

        mock_run_pipeline.side_effect = side_effect_run_pipeline

        args = MagicMock()
        args.config = "config.yaml"
        args.sensitivity = "medium"  # CLI default
        args.algorithm = "zscore"
        args.verbose = False

        # Should be normal because config "low" sensitivity (threshold 3.0) > 2.5
        with self.assertRaises(SystemExit) as cm:
            run_detection(args)

        self.assertEqual(cm.exception.code, 0)
