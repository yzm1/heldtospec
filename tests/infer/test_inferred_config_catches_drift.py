"""What an inferred config does and does not notice.

`heldtospec infer` is only worth running if the config it writes catches the
problems the data later develops. Each drift below is applied to the same
dataset the config was inferred from, and the run's verdict is asserted -- so
"infer produces a useful config" is a measurement rather than a claim.

It catches every value-level drift tried: nulls appearing in a column observed
without them, duplicates in one observed unique, a numeric column leaving its
range, a column disappearing, an unexpected value in a low-cardinality column,
and a column changing type.

It does not catch volume. There is no `row_count` check, deliberately: one
observation cannot say whether five rows tomorrow is a broken upstream job or
a quiet Sunday, and a bound guessed from a single sample false-alarms on the
first legitimate change. SCHEMA_INFERENCE.md now says so and points at
`heldtospec watch`, which learns volume from history instead of guessing it.

The collapse case is asserted here as *passing*. If it ever starts failing,
inference has gained a volume check and that documentation is stale.
"""

from __future__ import annotations

import subprocess
import sys

import polars as pl
import pytest

from heldtospec.errors import ExitCode
from tests.conftest import isolated_env


@pytest.fixture(scope="module")
def inferred(tmp_path_factory):
    workspace = tmp_path_factory.mktemp("infer")
    pl.DataFrame(
        {
            "id": list(range(1, 201)),
            "email": [f"user{i}@example.com" for i in range(1, 201)],
            "amount": [10.0 + (i % 490) for i in range(200)],
            "status": [["active", "pending", "closed"][i % 3] for i in range(200)],
        }
    ).write_csv(workspace / "clean.csv")

    generated = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "infer",
            "clean.csv",
            "-o",
            "inferred.yaml",
        ],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=600,
    )
    assert generated.returncode == 0, generated.stderr
    (workspace / "check.yaml").write_text(
        (workspace / "inferred.yaml").read_text().replace("clean.csv", "dirty.csv")
    )
    return workspace


def _verdict(workspace, frame: pl.DataFrame) -> int:
    frame.write_csv(workspace / "dirty.csv")
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "check.yaml"],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=600,
    ).returncode


@pytest.fixture
def clean(inferred):
    return pl.read_csv(inferred / "clean.csv")


def test_the_data_it_came_from_still_passes(inferred, clean):
    """Otherwise every failure below could be the config being simply wrong."""
    assert _verdict(inferred, clean) == ExitCode.SUCCESS


@pytest.mark.parametrize(
    ("drift", "change"),
    [
        (
            "nulls in a column observed without them",
            lambda d: d.with_columns(
                pl.when(pl.arange(0, d.height) < 20)
                .then(None)
                .otherwise(pl.col("id"))
                .alias("id")
            ),
        ),
        (
            "duplicates in a column observed unique",
            lambda d: d.with_columns(pl.lit(1).alias("id")),
        ),
        (
            "a numeric column leaving its range",
            lambda d: d.with_columns((pl.col("amount") * 1000).alias("amount")),
        ),
        (
            "an unexpected low-cardinality value",
            lambda d: d.with_columns(pl.lit("UNEXPECTED").alias("status")),
        ),
        (
            "a column changing type",
            lambda d: d.with_columns(("X" + pl.col("id").cast(pl.Utf8)).alias("id")),
        ),
    ],
)
def test_it_catches_value_level_drift(inferred, clean, drift, change):
    assert _verdict(inferred, change(clean)) != ExitCode.SUCCESS, drift


def test_it_catches_a_missing_column(inferred, clean):
    """Rejected before the run starts, so it exits 1 rather than 3."""
    assert _verdict(inferred, clean.drop("status")) == ExitCode.CONFIG_ERROR


def test_it_does_not_catch_a_collapse_in_row_count(inferred, clean):
    """The documented gap, asserted so the documentation cannot go stale.

    Two hundred rows become five and the run passes, because every remaining
    row still looks like the ones observed. If this starts failing, inference
    has gained a volume check and SCHEMA_INFERENCE.md needs revisiting.
    """
    assert _verdict(inferred, clean.head(5)) == ExitCode.SUCCESS


def test_the_generated_config_really_has_no_row_count_check(inferred):
    """The cause of the gap above, stated directly rather than inferred from
    behaviour."""
    assert "row_count" not in (inferred / "inferred.yaml").read_text()
