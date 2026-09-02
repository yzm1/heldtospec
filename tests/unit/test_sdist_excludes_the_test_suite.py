"""A source distribution ships the project, not the project's test suite.

`MANIFEST.in` said nothing about `tests/`, so setuptools' defaults decided, and
they shipped exactly one of the 377 files: `tests/test_cli_doctor.py`, the only
one sitting at the top level of `tests/` rather than in a subdirectory. One of
377 is wrong whichever way the question is answered - a downstream packager can
neither run the suite nor rely on it being absent.

The plugin scaffold under `src/heldtospec/cli/templates/` is a different matter: it
ships its own tests deliberately, as package data, so that `heldtospec create-plugin`
produces a project with a working test file. `prune` is relative to the project
root and leaves it alone.
"""

import pathlib
import subprocess
import sys
import tarfile

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def sdist_names(tmp_path_factory) -> list[str]:
    out = tmp_path_factory.mktemp("sdist")
    completed = subprocess.run(
        [sys.executable, "-m", "build", "--sdist", "--outdir", str(out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    archives = list(out.glob("heldtospec-*.tar.gz"))
    assert archives, "no source distribution was produced"
    with tarfile.open(archives[0], "r:gz") as archive:
        prefix = archives[0].name.removesuffix(".tar.gz") + "/"
        return [n.removeprefix(prefix) for n in archive.getnames()]


def test_the_repositorys_own_tests_are_absent(sdist_names):
    shipped = sorted(n for n in sdist_names if n.startswith("tests/"))
    assert shipped == [], f"the sdist ships the project's test suite: {shipped}"


def test_the_plugin_scaffold_keeps_its_tests(sdist_names):
    """The prune must not have taken the scaffold's tests with it.

    `heldtospec create-plugin` copies this directory verbatim; without the test
    file the generated project has none.
    """
    scaffold = "src/heldtospec/cli/templates/plugin/tests/test_metrics.py"
    assert scaffold in sdist_names


def test_the_sdist_still_carries_the_package(sdist_names):
    """Guard: an over-broad prune would empty the distribution, and the two
    assertions above would both pass on an empty archive."""
    assert any(n.startswith("src/heldtospec/") for n in sdist_names)
    assert "pyproject.toml" in sdist_names
    assert len(sdist_names) > 200
