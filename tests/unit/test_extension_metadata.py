"""Satellite packages use current, warning-clean packaging metadata."""

from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ("quivra-llm", "quivra-ml", "quivra-stats")


@pytest.mark.parametrize("name", PACKAGES)
def test_extension_uses_spdx_license_metadata(name):
    root = REPO_ROOT / "packages" / name
    with (root / "pyproject.toml").open("rb") as stream:
        config = tomllib.load(stream)

    project = config["project"]
    assert project["license"] == "Apache-2.0"
    assert project["license-files"] == ["LICENSE"]
    assert not any(
        classifier.startswith("License ::")
        for classifier in project.get("classifiers", [])
    )
    for relative in project["license-files"]:
        assert (root / relative).is_file()


@pytest.mark.parametrize("name", PACKAGES)
def test_extension_build_backend_supports_pep_639(name):
    with (REPO_ROOT / "packages" / name / "pyproject.toml").open("rb") as stream:
        requirements = tomllib.load(stream)["build-system"]["requires"]

    assert requirements == ["setuptools>=80.3.1"]


def test_the_package_list_matches_what_is_actually_shipped():
    """`PACKAGES` is written out by hand and nothing derives it, so a fourth
    distribution added under `packages/` would ship with none of the metadata
    above checked - SPDX licence, classifiers, requires-python, the lot.

    Deriving the list here instead of in the parametrize keeps the failure
    legible: parametrising over the filesystem would silently start passing on
    an empty directory, whereas this says which package is unaccounted for.
    """
    shipped = {
        path.name
        for path in (REPO_ROOT / "packages").iterdir()
        if (path / "pyproject.toml").is_file()
    }
    assert shipped, "no distributions found under packages/ - the scan is broken"
    assert shipped == set(PACKAGES), {
        "shipped but unchecked": sorted(shipped - set(PACKAGES)),
        "listed but absent": sorted(set(PACKAGES) - shipped),
    }
