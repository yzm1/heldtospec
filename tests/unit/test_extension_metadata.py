"""Satellite packages use current, warning-clean packaging metadata."""

from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ("heldtospec-llm", "heldtospec-ml", "heldtospec-stats")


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


def _authors(name: str) -> list[dict]:
    root = REPO_ROOT / "packages" / name
    with (root / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"].get("authors", [])


@pytest.mark.parametrize("name", PACKAGES)
def test_no_extension_ships_a_placeholder_contact_address(name):
    """`heldtospec-stats` shipped `maintainers@heldtospec.dev` while its two siblings
    carried no address at all. PyPI renders that field, so a placeholder is an
    invitation to write somewhere nobody reads.

    The check is for a *contact* that cannot be verified here rather than for
    that one string: any address on a domain the project does not demonstrably
    control is the same problem under a different spelling.
    """
    for author in _authors(name):
        email = author.get("email", "")
        assert not email.endswith("@heldtospec.dev"), (
            f"{name} ships a placeholder contact address: {email}"
        )


def test_the_extensions_agree_on_author_metadata():
    """Three packages had two conventions. Which one is right is a maintainer's
    call; that they disagree is not, and nothing noticed for as long as nothing
    looked."""
    shapes = {
        name: sorted(a.get("name", "") for a in _authors(name)) for name in PACKAGES
    }
    distinct = {tuple(v) for v in shapes.values()}
    assert len(distinct) == 1, f"extension author metadata disagrees: {shapes}"
