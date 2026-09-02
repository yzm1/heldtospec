"""A typed package must say so, or its types reach nobody.

Every distribution in this repository is annotated -- `disallow_untyped_defs`
is on, and `mypy src/ packages/*/src/` passes over all 274 files. The core
package ships `py.typed`, so a downstream `mypy` reads those annotations. The
three extension packages did not, so `heldtospec_llm`, `heldtospec_ml` and
`heldtospec_stats` arrived at a consumer as untyped modules: fully annotated
source, and a type checker told to ignore it.

Nothing else had to change. Setuptools includes a `py.typed` sitting inside
the package directory in both the wheel and the sdist without a package-data
declaration, which was checked by building each distribution and reading the
archive rather than assumed.

The marker is derived from the packages present, not from a list, so a fourth
distribution is covered the day it is added.
"""

from __future__ import annotations

import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
PACKAGES = REPO / "packages"


def _distributions() -> list[pathlib.Path]:
    """Every directory under `packages/` that declares a project."""
    return sorted(p for p in PACKAGES.iterdir() if (p / "pyproject.toml").is_file())


def _package_dir(distribution: pathlib.Path) -> pathlib.Path:
    """The importable package inside a `src/` layout."""
    candidates = [
        child
        for child in (distribution / "src").iterdir()
        if child.is_dir() and not child.name.endswith(".egg-info")
    ]
    assert len(candidates) == 1, (distribution.name, candidates)
    return candidates[0]


def test_there_are_distributions_to_check():
    """Without this a renamed directory turns the sweep into a no-op."""
    assert len(_distributions()) >= 3, _distributions()


@pytest.mark.parametrize("distribution", _distributions(), ids=lambda p: p.name)
def test_the_package_ships_a_py_typed_marker(distribution):
    marker = _package_dir(distribution) / "py.typed"
    assert marker.is_file(), (
        f"{distribution.name} is annotated but ships no py.typed, so a "
        "downstream type checker ignores it"
    )


def test_the_core_package_ships_one_too():
    """The one that was already right, so a refactor cannot quietly drop it."""
    assert (REPO / "src" / "heldtospec" / "py.typed").is_file()


@pytest.mark.parametrize("distribution", _distributions(), ids=lambda p: p.name)
def test_the_marker_is_empty_as_the_convention_requires(distribution):
    """PEP 561 defines `py.typed` as a marker. Content in it is not read, and
    a stray edit there would be silently meaningless."""
    marker = _package_dir(distribution) / "py.typed"
    assert marker.read_text().strip() == "", marker
