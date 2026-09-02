"""`heldtospec doctor -c` must not be the least thorough way to check a config.

doctor loaded the config and treated that as validation -- "We try to load the
config which implicitly validates it" -- but loading checks schema and
structure only. It printed

    ✅ Configuration is valid!

for a config naming a metric that does not exist, and for one using an unknown
scope. Both are rejected by `--validate-config` and both fail at run time. The
command someone reaches for when something is wrong was the one least likely
to tell them what.

Both now call `validator.collect_config_issues`, so they cannot drift apart:
the fix is a shared function rather than a second copy of the same checks.

`badpath` stays 0 for both. Neither reads source data -- that is the contract
of `--validate-config` -- and the run exits 2 on the missing file, which is
the right division of labour and is asserted here so a future change cannot
quietly make validation read data.
"""

import subprocess
import sys

import polars as pl
import pytest

CONFIG = """version: "0.2"
sources:
  - name: main
    files:
      - alias: main
        path: {path}
validate:
  - name: t
    dataset: main
    scope: {scope}
    checks: [{metric}]
"""


@pytest.fixture
def workspace(tmp_path):
    pl.DataFrame({"v": range(10)}).write_csv(tmp_path / "d.csv")
    return tmp_path


def _write(directory, name, *, scope="table", metric="row_count", path=None):
    config = directory / f"{name}.yaml"
    config.write_text(
        CONFIG.format(path=path or directory / "d.csv", scope=scope, metric=metric)
    )
    return config


def _codes(config):
    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "heldtospec", *args],
            capture_output=True,
            text=True,
            timeout=300,
        ).returncode

    return (
        run("doctor", "-c", str(config)),
        run("--config", str(config), "--validate-config"),
        run("--config", str(config)),
    )


def test_a_valid_config_passes_everywhere(workspace):
    assert _codes(_write(workspace, "good")) == (0, 0, 0)


@pytest.mark.parametrize(
    ("name", "kwargs"),
    [
        ("badmetric", {"metric": "no_such_metric"}),
        ("badscope", {"scope": "not_a_scope"}),
    ],
)
def test_doctor_rejects_what_validate_config_rejects(workspace, name, kwargs):
    doctor, validate, run = _codes(_write(workspace, name, **kwargs))

    assert (doctor, validate, run) == (1, 1, 1)


def test_doctor_says_what_is_wrong_not_just_that_it_is(workspace):
    """An exit code alone would send the user back to guessing."""
    config = _write(workspace, "badmetric", metric="no_such_metric")

    result = subprocess.run(
        [sys.executable, "-m", "heldtospec", "doctor", "-c", str(config)],
        capture_output=True,
        text=True,
        timeout=300,
    )

    combined = result.stdout + result.stderr
    assert "Configuration is valid" not in combined, combined
    assert "no_such_metric" in combined, combined


def test_neither_validation_path_reads_the_data(workspace):
    """A missing file is the run's business, and must stay that way."""
    config = _write(workspace, "badpath", path=workspace / "MISSING.csv")

    doctor, validate, run = _codes(config)

    assert (doctor, validate) == (0, 0)
    assert run == 2
