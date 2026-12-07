"""`heldtospec generate` claims to produce data that satisfies a config's checks.

Its help says so: "Generate synthetic data that satisfies a config's own
checks ... bounds and uniqueness are inferred from the metrics and thresholds
the config declares." `_apply_threshold` read `rule.min` and `rule.max` and
never `rule.eq`, so a config asking for

    column_min: {eq: 42.0}
    column_max: {eq: 42.0}

generated values from -964 to 948 -- data that fails the very config it came
from, with `generate` exiting 0.

Pinning both bounds to the same value collapses the range, so every row is
that value, which is what the pair asks for.

One case remains out of reach and is asserted here rather than left to be
rediscovered: an `eq` on one bound only. `column_min: {eq: 5}` means the
minimum must be *exactly* 5, and a generator drawing from a range respects the
bound without attaining it -- 30 rows in [5, 100] came out with a minimum of
6.67. Fixing that needs the generator to place a row on the bound, which is a
change to how values are produced rather than how they are planned.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import polars as pl
import pytest

from heldtospec.errors import ExitCode
from tests.conftest import isolated_env


def _config(tmp_path, thresholds: str, name: str) -> str:
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        textwrap.dedent("""
        sources: [{name: s, files: [{alias: m, path: data.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: each_column
            column_metrics:
              - {cols: [v], metrics: [column_min, column_max, column_null_percentage]}
            column_thresholds:
              v:
        """).rstrip("\n")
        + "\n"
        + textwrap.indent(textwrap.dedent(thresholds), "        ")
    )
    return str(path)


def _generate(tmp_path, config: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "generate",
            "-c",
            config,
            "-o",
            str(tmp_path),
            "--rows",
            "30",
            "--seed",
            "3",
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    )


def _validate_generated(tmp_path, config: str) -> int:
    """Point the config at what was generated and run it."""
    text = pl.read_parquet(tmp_path / "s.parquet")
    assert text.height == 30, text
    checking = tmp_path / "check.yaml"
    checking.write_text(
        pathlib_read(config).replace("path: data.csv", "path: s.parquet")
    )
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(checking)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    ).returncode


def pathlib_read(path: str) -> str:
    import pathlib

    return pathlib.Path(path).read_text()


BOTH_EQ = """
column_min: {eq: 42.0}
column_max: {eq: 42.0}
"""
RANGED = """
column_min: {min: 0.0}
column_max: {max: 1000.0}
"""
NARROW = """
column_min: {min: 500.0}
column_max: {max: 600.0}
"""
EQ_ON_ONE_BOUND = """
column_min: {eq: 5.0}
column_max: {max: 100.0}
"""


def test_an_eq_on_both_bounds_pins_every_value(tmp_path):
    config = _config(tmp_path, BOTH_EQ, "both_eq")
    assert _generate(tmp_path, config).returncode == 0

    values = pl.read_parquet(tmp_path / "s.parquet")["v"].to_list()
    assert set(values) == {42.0}, sorted(set(values))[:5]


def test_that_data_then_passes_the_config_it_came_from(tmp_path):
    """The claim in the help, checked end to end."""
    config = _config(tmp_path, BOTH_EQ, "both_eq")
    _generate(tmp_path, config)
    assert _validate_generated(tmp_path, config) == ExitCode.SUCCESS


@pytest.mark.parametrize(
    ("label", "thresholds"), [("ranged", RANGED), ("narrow band", NARROW)]
)
def test_ordinary_bounds_still_work(tmp_path, label, thresholds):
    """The fix reads `eq` only where `min`/`max` are absent, so it must not
    disturb the cases that already worked."""
    config = _config(tmp_path, thresholds, label.replace(" ", "_"))
    assert _generate(tmp_path, config).returncode == 0
    assert _validate_generated(tmp_path, config) == ExitCode.SUCCESS


def test_an_eq_on_one_bound_is_respected_but_not_attained(tmp_path):
    """The remaining limitation, pinned as a measurement.

    Every value lands inside the bound, so the planner did read the `eq`. The
    minimum is not exactly it, because the generator draws from a range and
    nothing places a row on the edge. If this ever starts passing, the
    generator has gained that ability and the docstring above is stale.
    """
    config = _config(tmp_path, EQ_ON_ONE_BOUND, "eq_one")
    assert _generate(tmp_path, config).returncode == 0

    values = pl.read_parquet(tmp_path / "s.parquet")["v"]
    assert values.min() >= 5.0, "the bound must at least be respected"
    assert values.max() <= 100.0
    assert values.min() != 5.0, (
        "the generator now attains the bound; update the note in this module"
    )


IMPOSSIBLE = """
column_min: {min: 900.0}
column_max: {max: 100.0}
"""
IMPOSSIBLE_VIA_EQ = """
column_min: {eq: 900.0}
column_max: {eq: 100.0}
"""


@pytest.mark.parametrize(
    ("label", "thresholds"),
    [("ranged bounds", IMPOSSIBLE), ("eq bounds", IMPOSSIBLE_VIA_EQ)],
)
def test_contradictory_bounds_are_refused(tmp_path, label, thresholds):
    """Nothing can satisfy a minimum of 900 and a maximum of 100.

    `generate` used to produce data anyway and exit 0, so the next command --
    validating what had just been written -- failed with a threshold violation
    and no hint that the config, not the generator, was at fault. Refusing is
    the useful answer, because the promise of `generate` is that its output
    passes the config it came from, and here no output can.
    """
    config = _config(tmp_path, thresholds, label.replace(" ", "_"))
    completed = _generate(tmp_path, config)

    assert completed.returncode == ExitCode.CONFIG_ERROR, completed.stdout
    output = completed.stdout + completed.stderr
    assert "no data can satisfy" in output, output
    assert "900" in output and "100" in output, "name both bounds"
    assert not (tmp_path / "s.parquet").exists(), (
        "refusing must not also leave a file behind"
    )


def test_a_satisfiable_narrow_range_is_not_mistaken_for_one(tmp_path):
    """min 500 / max 600 is tight but fine; the check must not over-reach."""
    config = _config(tmp_path, NARROW, "still_fine")
    assert _generate(tmp_path, config).returncode == 0
    assert _validate_generated(tmp_path, config) == ExitCode.SUCCESS


def test_bounds_of_different_kinds_are_left_alone(tmp_path):
    """A numeric bound against a string one is a different confusion, and
    guessing at its meaning here would report the wrong problem."""
    from heldtospec.generate.planner import _reject_unsatisfiable_bounds

    class _Spec:
        name = "v"
        min_value = "zebra"
        max_value = 100

    _reject_unsatisfiable_bounds(_Spec())  # must not raise
