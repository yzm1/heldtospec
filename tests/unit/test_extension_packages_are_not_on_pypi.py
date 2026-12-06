"""The ML and LLM metrics ship in this repository, not on PyPI.

`docs/GETTING_STARTED.md` said "HeldToSpec has optional packages for ML and LLM
metrics" and gave `pip install -e packages/heldtospec-ml`, without saying that
needs a source checkout. Someone installing from PyPI has no `packages/`
directory, and no extra supplies these either: `heldtospec[all]` expands to
`heldtospec[db]`, `heldtospec[excel]` and so on -- optional *dependencies*, not these
distributions. `release.yml` builds the root project only.

So a PyPI user reading FEATURES.md, which lists `linreg_r2` as available "from
the optional heldtospec-ml package", had no way to obtain it. The documentation
now says so.

Whether these should be published is a decision, not a defect; this pins the
description against the state of the build so that if they ever are published,
the wording has to be revisited rather than quietly going stale.
"""

import pathlib
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GETTING_STARTED = REPO_ROOT / "docs/GETTING_STARTED.md"


def _root_extras() -> dict:
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["optional-dependencies"]


def test_the_packages_directory_holds_distributions():
    """Guard: an empty scan would make the claims below vacuous."""
    found = sorted(p.name for p in (REPO_ROOT / "packages").iterdir() if p.is_dir())
    assert found, "no distributions under packages/"


def test_no_extra_installs_an_extension_package():
    """The reason a PyPI user cannot reach these metrics."""
    supplied = {
        name: [d for d in deps if "heldtospec-ml" in d or "heldtospec-llm" in d]
        for name, deps in _root_extras().items()
    }
    offenders = {name: hits for name, hits in supplied.items() if hits}

    assert not offenders, (
        f"an extra now installs an extension package: {offenders}. "
        f"docs/GETTING_STARTED.md says they need a source checkout."
    )


def test_getting_started_says_a_checkout_is_needed():
    """The claim has to be there; its exact wording does not.

    This asserted the literal `"not published to PyPI"` and broke when the
    sentence became "not *yet* published to PyPI" -- a copy edit that made the
    page more accurate, not less. A prose test that pins a phrase word for word
    fails on the edits it should welcome and teaches the next person to write
    around it, so it matches the statement instead.
    """
    text = GETTING_STARTED.read_text()

    assert re.search(r"not (yet )?published to PyPI", text), (
        "GETTING_STARTED must say the extension packages are not on PyPI; a "
        "reader who tries `pip install heldtospec-ml` gets a name that does "
        "not exist and no hint of why."
    )
    assert "source checkout" in text


def test_the_documented_paths_exist():
    """The instructions must point at directories that are really there."""
    text = GETTING_STARTED.read_text()

    for package in ("heldtospec-ml", "heldtospec-llm"):
        assert f"packages/{package}" in text, package
        assert (REPO_ROOT / "packages" / package).is_dir(), package
