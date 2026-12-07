"""What `--streaming` may and may not change about a result.

PERFORMANCE.md states the contract: streaming aggregates in chunks, so the
summation order differs and a result can move in its last bits; each mode is
deterministic with itself; and the difference is at the scale of float64
rounding, so it reaches no ordinary threshold.

That note previously carried a five-row example with exact digits. It
reproduced when written and does not on Polars 1.43.2 -- a frame that small is
no longer chunked, and both modes now agree on it exactly. The digits decayed
because they were pinned to a Polars version rather than to a property.

So this asserts the property. The two modes must agree to within float64
rounding and each must be self-consistent; whether they are bit-identical on
any given input is Polars' business and may change with any release. A test
demanding the exact decimals would fail on an upgrade that broke nothing.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap

import polars as pl
import pytest

from tests.conftest import isolated_env

#: Large enough that the streaming engine chunks it. The five-row column the
#: documentation used to name is not.
ROWS = [1.0] * 300_000 + [2.0] * 200_000


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    path = tmp_path_factory.mktemp("streaming")
    pl.DataFrame({"v": ROWS}).write_parquet(path / "d.parquet")
    (path / "c.yaml").write_text(
        textwrap.dedent("""
        sources: [{name: s, files: [{alias: m, path: d.parquet}]}]
        validate:
          - name: t
            dataset: s
            scope: each_column
            column_metrics: [{cols: [v], metrics: [column_stddev, column_mean]}]
        """)
    )
    return path


def _values(workspace, streaming: bool) -> dict[str, float]:
    out = workspace / ("s.json" if streaming else "m.json")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            "c.yaml",
            *(["--streaming"] if streaming else []),
            "--format",
            "json",
            "--out",
            out.name,
        ],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=900,
    )
    assert completed.returncode == 0, completed.stderr[-500:]
    return {row["metric"]: row["value"] for row in json.loads(out.read_text())}


def test_both_modes_produce_every_metric(workspace):
    """Otherwise a comparison below could pass over an empty intersection."""
    in_memory = _values(workspace, streaming=False)
    streamed = _values(workspace, streaming=True)

    assert set(in_memory) == set(streamed) == {"column_stddev", "column_mean"}


@pytest.mark.parametrize("metric", ["column_stddev", "column_mean"])
def test_the_two_modes_agree_to_float64_rounding(workspace, metric):
    """The claim that matters: the difference cannot reach a real threshold.

    Not `==`, because chunked summation need not be bit-identical, and not a
    fixed decimal, because that is what decayed last time.

    The tolerance is doing real work here, and only for `column_stddev`:
    replacing this with plain `==` fails with 0.48989843845531905 against
    0.4898984384553191, while `column_mean` agrees exactly. Not every
    aggregation chunks differently.

    `pytest.approx(x, rel=0)` is not a way to check that -- it keeps a default
    absolute tolerance of 1e-12, which swallows a difference of 5e-17. Use
    plain equality to see whether the two modes really differ.
    """
    in_memory = _values(workspace, streaming=False)[metric]
    streamed = _values(workspace, streaming=True)[metric]

    assert in_memory == pytest.approx(streamed, rel=1e-12), (
        f"{metric}: {in_memory!r} vs {streamed!r} is further apart than "
        "float64 rounding explains"
    )


@pytest.mark.parametrize("streaming", [False, True], ids=["in-memory", "streaming"])
def test_each_mode_is_deterministic_with_itself(workspace, streaming):
    """PERFORMANCE.md promises this, and it is the part a baseline depends on:
    a metric that moved between two runs of the same mode would poison every
    anomaly comparison built on it."""
    first = _values(workspace, streaming)
    second = _values(workspace, streaming)

    assert first == second


def test_a_small_frame_is_not_expected_to_differ(tmp_path):
    """Records why the documentation's old example stopped reproducing.

    Five rows are not chunked on Polars 1.43.2, so both modes agree exactly.
    This is not a requirement -- if a future Polars chunks more eagerly and
    they diverge, the tolerance test above still holds and this one should be
    relaxed rather than treated as a regression.
    """
    frame = pl.LazyFrame({"v": [1.0, 1.0, 1.0, 2.0, 2.0]})

    in_memory = frame.select(pl.col("v").std()).collect().item()
    streamed = frame.select(pl.col("v").std()).collect(engine="streaming").item()

    assert in_memory == pytest.approx(streamed, rel=1e-12)
