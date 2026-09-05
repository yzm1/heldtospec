"""Every command CONTRIBUTING tells a contributor to run must be enforced.

CONTRIBUTING lists eleven commands as the gate to run before opening a pull
request. A contributor takes that list on trust: if a step is documented and
enforced nowhere, they run it, it passes, and nothing would have stopped them
had it failed. If a step is enforced but undocumented, they are surprised by a
red build.

Both directions are checked here, and both mechanisms count. Most steps are a
`run:` line in `ci.yml`. `python tools/check_todos.py` is not -- it is enforced
by `test_check_todos_tool.py`, which runs the tool over the whole repository,
and CI runs the suite. Reading `ci.yml` alone would say that step is
unenforced, which is why the mechanism is named here rather than assumed.

Auditing this turned up nothing broken; it is the drift that follows a release
this is for. Written after discovering I had been running `mypy src/` where
the documented command is `mypy src/ packages/*/src/` -- 258 files against 274.
The difference happened to be clean, and nothing would have said otherwise.
"""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]

#: Steps enforced by the test suite rather than by a `run:` line, with the
#: test that does it. CI runs the suite, so these are enforced -- just not
#: where someone reading the workflow would look.
ENFORCED_BY_A_TEST = {
    "python tools/check_todos.py": "tests/unit/test_check_todos_tool.py",
    "python tools/check_mutation_baseline.py": (
        "tests/unit/test_a_recorded_mutation_score_still_describes_the_tree.py"
    ),
}


def _documented_gate() -> list[str]:
    """The commands in CONTRIBUTING's pre-PR block, comments stripped."""
    text = (REPO / "CONTRIBUTING.md").read_text(encoding="utf-8")
    block = re.search(r"```bash\n(python -m ruff check[^`]+)```", text)
    assert block is not None, "the gate block in CONTRIBUTING.md was not found"
    return [
        line.split("#")[0].strip()
        for line in block.group(1).splitlines()
        if line.strip()
    ]


def _ci_run_lines() -> str:
    workflow = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    return "\n".join(
        step.get("run") or ""
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
    )


def _core(command: str) -> str:
    """The part CI would also write, without the `python -m` prefix."""
    return command.removeprefix("python -m ").strip()


def test_the_gate_block_is_found_and_substantial():
    """Without this, a changed heading turns every assertion below into a
    check on an empty list."""
    gate = _documented_gate()
    assert len(gate) >= 10, gate
    assert any("pytest tests/" in c for c in gate), gate


@pytest.mark.parametrize("command", _documented_gate())
def test_each_documented_step_is_enforced_somewhere(command):
    if command in ENFORCED_BY_A_TEST:
        enforcing = REPO / ENFORCED_BY_A_TEST[command]
        assert enforcing.exists(), f"{command} claims {enforcing}, which is absent"
        return

    core = _core(command)
    # `python -m build` becomes `python -m build --outdir ...` in CI, and
    # `twine check dist/*` becomes `twine check dist/first/* dist/second/*`,
    # so the first two words are what has to match rather than the whole line.
    head = " ".join(core.split()[:2])
    assert head in _ci_run_lines(), (
        f"CONTRIBUTING documents `{command}` and no ci.yml step runs it. "
        "Either add it to CI, or record which test enforces it in "
        "ENFORCED_BY_A_TEST."
    )


def test_every_entry_in_the_exemption_list_is_still_documented():
    """An exemption for a step CONTRIBUTING no longer lists is dead weight,
    and hides the day that step comes back unenforced."""
    gate = _documented_gate()
    stale = sorted(c for c in ENFORCED_BY_A_TEST if c not in gate)
    assert stale == [], stale


def test_mypy_is_documented_over_the_packages_too():
    """The specific subset that prompted this file: `src/` alone is 258 files,
    `src/ packages/*/src/` is 274."""
    gate = _documented_gate()
    mypy = [c for c in gate if "mypy" in c]
    assert mypy, gate
    assert "packages" in mypy[0], mypy
