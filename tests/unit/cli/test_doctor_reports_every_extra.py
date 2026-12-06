"""`doctor` must report on every optional extra, not a hand-picked subset.

The dependency table was a hardcoded list of seven packages, against thirteen
optional extras. Absent: `scipy` (stats), `s3fs`, `gcsfs`, `adlfs`,
`prometheus-client` (observability) and `psutil` (memory).

That is the failure mode a diagnostic can least afford. Someone whose S3
source will not load runs `heldtospec doctor`, sees a clean table, and concludes
their dependencies are fine -- when the missing `s3fs` is the whole problem
and the table simply never looked. A diagnostic reporting on half of what can
be missing is worse than one that says nothing, because it is believed.

The list is derived from the installed distribution's own metadata now, so it
cannot drift from `pyproject.toml`. This test holds that: a new extra is
covered the day it is added, without anyone remembering.
"""

import pathlib
import re

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
from packaging.requirements import Requirement

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]

#: Bundles of other extras, and the ones for working on HeldToSpec rather than
#: using it. `cloud` adds nothing of its own; a user missing `s3fs` wants to
#: be told `heldtospec[s3]`.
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
        [sys.executable, "-m", "heldtospec", "doctor"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return result.stdout + result.stderr


@pytest.mark.parametrize("extra", sorted(_declared_extras()))
def test_the_extra_appears_in_the_dependency_table(extra: str, doctor_output: str):
    assert extra in doctor_output, (
        f"`heldtospec doctor` does not report on anything from `heldtospec[{extra}]`, "
        "so a user whose problem is that missing extra sees a clean table and "
        "looks elsewhere."
    )


def test_the_table_names_the_extra_rather_than_prose(doctor_output: str):
    """The label is what goes in `pip install heldtospec[...]`.

    It used to read "Delta Lake", which is friendlier and does not tell you
    that the fix is `heldtospec[delta]`. Someone reading a "Not installed" row is
    about to ask exactly that.
    """
    assert "delta" in doctor_output
    assert "Delta Lake" not in doctor_output


def test_a_core_package_is_not_listed_twice():
    """`fsspec` is core *and* part of the s3, gcs and azure extras.

    Two rows disagreeing about what a package is reads as a bug in the
    diagnostic, which is the last place to have one.
    """
    from heldtospec.cli.doctor import _optional_dependencies as optional

    reported = {name for name, _ in optional(exclude=frozenset({"fsspec"}))}

    assert "fsspec" not in reported


def _declared_core() -> set[str]:
    """Core requirements whose environment marker applies to this Python."""
    from packaging.requirements import Requirement

    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    applicable = set()
    for entry in config["project"]["dependencies"]:
        requirement = Requirement(entry)
        if requirement.marker is None or requirement.marker.evaluate():
            applicable.add(requirement.name.lower())
    return applicable


def test_there_is_core_to_check():
    """Guard: an empty set would make the sweep below pass vacuously."""
    assert len(_declared_core()) >= 8


@pytest.mark.parametrize("package", sorted(_declared_core()))
def test_every_core_requirement_appears_in_the_dependency_table(
    package: str, doctor_output: str
):
    """The same hand-written-list problem the extras had, one column over.

    `core` was six entries against twelve requirements: `packaging`,
    `questionary`, `requests`, `rstr`, `tabulate` and `tomli` were absent. A
    user whose `tabulate` was broken got a table of green ticks that never
    looked at it -- the failure this file's docstring describes, in the half of
    the table that is not optional.
    """
    assert re.search(
        rf"^\s+{re.escape(package)}\s+Core\s", doctor_output, re.MULTILINE
    ), (
        f"{package} is a core requirement and `heldtospec doctor` does not report "
        f"it.\n{doctor_output}"
    )


def test_a_requirement_that_does_not_apply_is_not_called_missing(doctor_output: str):
    """`tomli` is required only before 3.11; on a later Python it is absent by
    design, and a diagnostic that flags it teaches people to ignore it."""
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    inapplicable = sorted(
        Requirement(entry).name.lower()
        for entry in config["project"]["dependencies"]
        if (marker := Requirement(entry).marker) is not None and not marker.evaluate()
    )
    if not inapplicable:
        pytest.skip("every core requirement applies to this interpreter")

    reported = [
        name
        for name in inapplicable
        if re.search(rf"^\s+{re.escape(name)}\s+Core\s", doctor_output, re.MULTILINE)
    ]

    assert not reported, (
        f"{reported} do not apply to this Python and `doctor` lists them "
        "anyway, so a correct install looks broken"
    )
