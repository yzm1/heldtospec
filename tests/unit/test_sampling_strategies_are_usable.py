"""Stratified sampling did not work at all, from the CLI or from a config.

Every strategy hands back what it was given - except this one, which returned
the DataFrame it had collected internally. Every caller in the pipeline is
lazy (`ingest/core.py` does `lf = sampler.sample(lf)`), so the run died with
"Internal evaluator error - invalid data provided to metric" and exit 4.

Asking for it without a column was worse: a bare `ValueError` reached the CLI's
top-level handler, which reports "Unexpected critical error", prints a
traceback and exits 5 - the code that says HeldToSpec broke. There was no
`--stratify-col` flag either, so `--sample-strategy stratified` could only
ever produce that; the flag now exists and is covered below.
"""

import json
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from heldtospec.sampling.models import SamplingConfig, SamplingStrategy
from heldtospec.sampling.sampler import DataSampler

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATEGIES = ["head", "tail", "random", "stratified"]


def _config(strategy: str, **extra):
    if strategy == "stratified":
        extra.setdefault("stratify_col", "g")
    return SamplingConfig(
        enabled=True, strategy=SamplingStrategy(strategy), size=10, seed=1, **extra
    )


@pytest.fixture
def frame():
    return pl.LazyFrame({"g": ["a", "b"] * 50, "v": list(range(100))})


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_lazy_frame_stays_lazy(strategy, frame):
    """The bug: a lazy caller must not be handed a DataFrame."""
    assert isinstance(DataSampler(_config(strategy)).sample(frame), pl.LazyFrame)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_an_eager_frame_stays_eager(strategy, frame):
    """The other half of the contract, so the fix cannot over-correct."""
    result = DataSampler(_config(strategy)).sample(frame.collect())
    assert isinstance(result, pl.DataFrame)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_the_requested_size_is_returned(strategy, frame):
    """Guard: preserving the type is worthless if the sampling stopped."""
    out = DataSampler(_config(strategy)).sample(frame).collect()
    assert out.height == 10


def test_stratified_preserves_the_group_proportions(frame):
    """What distinguishes it from random: each stratum keeps its share."""
    out = DataSampler(_config("stratified")).sample(frame).collect()
    counts = dict(out.group_by("g").len().iter_rows())
    assert counts == {"a": 5, "b": 5}, counts


def test_asking_for_stratified_without_a_column_is_a_config_error(tmp_path):
    """Exit 1 and an actionable message, not exit 5 and a traceback."""
    pl.DataFrame({"g": ["a", "b"], "v": [1, 2]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "c.yaml").write_text(
        "version: '0.2'\n"
        "sources: [{name: m, files: [{alias: m, path: d.csv}]}]\n"
        "validate: [{name: t, dataset: m, scope: table, checks: [row_count]}]\n"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            "c.yaml",
            "--sample",
            "--sample-strategy",
            "stratified",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    combined = completed.stdout + completed.stderr

    assert completed.returncode == 1, (
        f"expected CONFIG_ERROR, got {completed.returncode}"
    )
    assert "Traceback (most recent call last)" not in combined
    assert "stratify_col" in combined
    # There is no flag for it, so the message has to say where it does live.
    assert "sampling:" in combined


def test_stratify_col_flag_makes_the_cli_choice_reachable(tmp_path):
    """`--sample-strategy stratified` needs a column, and a flag supplies it.

    Without `--stratify-col` the choice could not be satisfied from the
    command line at all: `_sampling_config_from_args` never set
    `stratify_col`, so every CLI stratified run failed.
    """
    csv = tmp_path / "s.csv"
    pl.DataFrame({"v": range(100), "g": ["a"] * 50 + ["b"] * 50}).write_csv(csv)
    config = tmp_path / "c.yaml"
    config.write_text(
        'version: "0.2"\n'
        "sources:\n  - name: src\n    files:\n"
        f"      - alias: t\n        path: {csv}\n"
        "validate:\n  - name: chk\n    dataset: src\n"
        "    scope: table\n    checks:\n      - row_count\n"
    )
    out = tmp_path / "o.json"
    base = [sys.executable, "-m", "heldtospec", "--config", str(config)]
    sample = ["--sample", "--sample-strategy", "stratified", "--sample-size", "10"]

    ok = subprocess.run(
        [*base, *sample, "--stratify-col", "g", "--format", "json", "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stderr
    assert json.loads(out.read_text())[0]["value"] == 10

    # Omitting it is a config fault, not an internal error.
    missing = subprocess.run([*base, *sample], capture_output=True, text=True)
    assert missing.returncode == 1, missing.stderr
    assert "Traceback" not in missing.stderr
    assert "--stratify-col" in missing.stderr
