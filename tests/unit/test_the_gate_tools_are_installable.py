"""Every tool the documented gate runs must come from the documented setup.

CONTRIBUTING tells a contributor to create a fresh virtualenv, run
`python -m pip install -e ".[dev]"`, and then run eleven commands before
opening a pull request. Seven of those commands are `python -m <tool>`. If one
of those tools is not a dependency of the `dev` extra, the documented sequence
fails on a clean machine at the step that names it.

`bandit` was exactly that: declared in no extra at all, so
`python -m bandit -c pyproject.toml ...` -- step 4 -- raised
`No module named bandit` in any fresh environment. It survived because every
machine that ran it had bandit from somewhere else, and because CI installed it
with an unpinned `pip install bandit` inside the job rather than from the
requirements file that pins every other quality tool.

Resolved from the declarations rather than from the running environment on
purpose: an interpreter that happens to have the tool installed globally is
what hid this in the first place.
"""

from __future__ import annotations

import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]

#: `python -m X` where the distribution providing X is not called X.
DISTRIBUTION_FOR_MODULE = {"mkdocs": "mkdocs"}


def _dev_distributions() -> set[str]:
    """Distribution names `pip install -e ".[dev]"` would pull, one level of
    self-referencing extras expanded."""
    manifest = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = manifest["project"]["optional-dependencies"]
    pending = list(extras["dev"])
    names: set[str] = set()
    while pending:
        requirement = pending.pop()
        own = re.match(r"^heldtospec\[([^\]]+)\]", requirement)
        if own:
            for extra in own.group(1).split(","):
                pending.extend(extras.get(extra.strip(), []))
            continue
        names.add(re.split(r"[<>=!\[;\s]", requirement, maxsplit=1)[0].lower())
    return names


def _gate_modules() -> list[str]:
    text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    block = re.search(r"```bash\n(python -m ruff check[^`]+)```", text)
    assert block is not None, "the gate block in CONTRIBUTING.md was not found"
    return sorted(set(re.findall(r"^python -m (\S+)", block.group(1), re.MULTILINE)))


def test_the_gate_runs_tools_as_modules():
    """Guard: a rewritten gate block must not silently empty this file."""
    modules = _gate_modules()

    assert len(modules) >= 5, modules
    assert "bandit" in modules, modules


def test_every_gate_tool_is_a_dependency_of_the_dev_extra():
    declared = _dev_distributions()
    missing = [
        module
        for module in _gate_modules()
        if DISTRIBUTION_FOR_MODULE.get(module, module) not in declared
    ]

    assert not missing, (
        f"CONTRIBUTING runs `python -m {missing[0]}` in the gate, but the "
        "`dev` extra it tells contributors to install does not provide it. "
        "On a clean machine that step fails with No module named "
        f"{missing[0]}. Missing: {missing}"
    )
