"""`doctor` must report on every optional extra, not a hand-picked subset.

The dependency table was a hardcoded list of seven packages, against thirteen
optional extras. Absent: `scipy` (stats), `s3fs`, `gcsfs`, `adlfs`,
`prometheus-client` (observability) and `psutil` (memory).

That is the failure mode a diagnostic can least afford. Someone whose S3
source will not load runs `lydite doctor`, sees a clean table, and concludes
their dependencies are fine -- when the missing `s3fs` is the whole problem
and the table simply never looked. A diagnostic reporting on half of what can
be missing is worse than one that says nothing, because it is believed.

The list is derived from the installed distribution's own metadata now, so it
cannot drift from `pyproject.toml`. This test holds that: a new extra is
covered the day it is added, without anyone remembering.
"""

import pathlib

import pytest
import tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]

#: Bundles of other extras, and the ones for working on Lydite rather than
#: using it. `cloud` adds nothing of its own; a user missing `s3fs` wants to
#: be told `lydite[s3]`.
AGGREGATE_OR_INTERNAL = {"all", "cloud", "dev", "docs"}


def _declared_extras() -> set[str]:
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    return set(config["project"]["optional-dependencies"]) - AGGREGATE_OR_INTERNAL


def test_there_are_extras_to_check():
    """Guard: an empty set would make the sweep below pass vacuously."""
    assert len(_declared_extras()) >= 10


@pytest.fixture(scope="module")
def doctor_output() -> str:
    """The real command's output, not the helper's return value.

    An earlier version of this test called `_optional_dependencies()`
    directly, so reverting `doctor` to a hardcoded list of three packages
    still passed -- it checked that the helper works, never that anything
    uses it. What matters is what a user sees.
    """
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "lydite", "doctor"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return result.stdout + result.stderr


@pytest.mark.parametrize("extra", sorted(_declared_extras()))
def test_the_extra_appears_in_the_dependency_table(extra: str, doctor_output: str):
    assert extra in doctor_output, (
        f"`lydite doctor` does not report on anything from `lydite[{extra}]`, "
        "so a user whose problem is that missing extra sees a clean table and "
        "looks elsewhere."
    )


def test_the_table_names_the_extra_rather_than_prose(doctor_output: str):
    """The label is what goes in `pip install lydite[...]`.

    It used to read "Delta Lake", which is friendlier and does not tell you
    that the fix is `lydite[delta]`. Someone reading a "Not installed" row is
    about to ask exactly that.
    """
    assert "delta" in doctor_output
    assert "Delta Lake" not in doctor_output


def test_a_core_package_is_not_listed_twice():
    """`fsspec` is core *and* part of the s3, gcs and azure extras.

    Two rows disagreeing about what a package is reads as a bug in the
    diagnostic, which is the last place to have one.
    """
    from lydite.cli.doctor import _optional_dependencies as optional

    reported = {name for name, _ in optional(exclude=frozenset({"fsspec"}))}

    assert "fsspec" not in reported
