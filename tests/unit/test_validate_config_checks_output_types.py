"""An output type nothing can write to is a config error, not a run error.

`--validate-config` checked metrics, scopes, validators, hooks and sampling
strategies. Output types were the one named reference it did not check:

    outputs:
      - type: console        # there is no `console`; the name is `stdout`

    --validate-config -> exit 0
    the actual run     -> exit 1, "Unknown output type 'console'. Available
                          types: csv, email, json, ..." under the banner
                          "Configuration Error"

which is the most expensive moment to learn of a typo: after every source is
loaded and every metric computed. `examples/ex_join_validation.yaml` shipped
exactly that.

There are two entry points and they are deliberately different functions -
`validate_config` builds every dataset, and the CLI flag must not read data -
so both are exercised here. A check wired into only one of them was how this
gap survived.
"""

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition, RootConfig
from heldtospec.output import output_registry
from heldtospec.registry import MetricMetadata
from heldtospec.validator import validate_config

REPO_ROOT = Path(__file__).resolve().parents[2]

CONFIG = """version: '0.2'
sources: [{{name: m, files: [{{alias: m, path: d.csv}}]}}]
validate: [{{name: t, dataset: m, scope: table, checks: [row_count]}}]
outputs:
  - type: {output_type}
"""


def _config(output_type: str) -> RootConfig:
    return RootConfig(
        datasets=[DataSourceDefinition(name="ds1", files=[])],
        analysis_tasks=[
            AnalysisTask(
                name="t", dataset="ds1", default_metrics=["metric1"], scope="table"
            )
        ],
        outputs=[{"type": output_type}],
    )


@pytest.fixture
def stubbed_registry():
    frame = MagicMock()
    frame.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    with (
        patch("heldtospec.validator.build_dataset", return_value=frame),
        patch(
            "heldtospec.validator.get_all_metrics",
            return_value={"metric1": MagicMock()},
        ),
        patch("heldtospec.validator.get_metric_metadata", return_value=metadata),
    ):
        yield


def _cli(tmp_path, output_type):
    (tmp_path / "d.csv").write_text("a\n1\n")
    config = tmp_path / "c.yaml"
    config.write_text(CONFIG.format(output_type=output_type))
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), "--validate-config"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def test_the_cli_flag_rejects_an_unknown_output(tmp_path):
    completed = _cli(tmp_path, "console")

    assert completed.returncode == 1
    combined = completed.stdout + completed.stderr
    assert "console" in combined
    # Name what is available, or the user has to run the pipeline to find out.
    assert "stdout" in combined


def test_the_cli_flag_suggests_a_near_miss(tmp_path):
    completed = _cli(tmp_path, "jsonn")
    combined = completed.stdout + completed.stderr
    assert "Did you mean" in combined and "json" in combined


@pytest.mark.parametrize("output_type", sorted(output_registry.list_available()))
def test_the_cli_flag_accepts_every_registered_output(output_type, tmp_path):
    """Guard: only genuinely unknown names may be rejected.

    Parametrised over the registry, so an output plugin added later is covered
    without editing this file.
    """
    completed = _cli(tmp_path, output_type)
    assert "Unknown output type" not in completed.stdout + completed.stderr


def test_the_library_entry_point_rejects_it_too(stubbed_registry):
    """`validate_config` is the other caller, and had the same gap."""
    report = validate_config(_config("console"))
    assert report.summary.status != "passed"
    assert any("console" in issue.message for issue in report.errors)


def test_the_library_entry_point_accepts_a_real_one(stubbed_registry):
    """Without this the assertion above could hold on a check that rejected
    every output."""
    assert validate_config(_config("json")).summary.status == "passed"
