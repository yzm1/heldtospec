"""A gate tool piped into anything reports the pipe's success, not its own.

A workflow step's exit status is the status of its pipeline's *last* command.
GitHub's default shell for `run:` is `bash -e`, without `pipefail`, so

    python tools/check_prose.py | tee prose-quality.md

reports whatever `tee` did. The tool could exit 1 on every line of the corpus
and the step would be green.

That was live here, and it cost nothing at the time: `check_prose.py` is a
report by design -- the workflow comment says so, and the line-level Vale
review is the gate. Which is precisely why it was worth closing. A trap that
is harmless today is one nobody looks at on the day it stops being harmless,
and giving that report a threshold is an obvious future change.

Found by asking the question `docs/OBLIGATION_SURVEY.md` puts under **V2**:
does each checker run somewhere that fires? The four other pipes in these
workflows are safe, and it is worth saying why rather than listing them --
`sha256sum --check` and `tr` are the last command in their pipelines, so their
failure *is* the step's, and `echo` cannot fail. Only a pipeline whose
non-final command can fail masks anything.

This test is narrow on purpose. It does not try to judge which arbitrary shell
pipeline is safe. It asserts one thing that is always true: **a tool from this
repository's own `tools/` directory is run to be believed**, so its exit code
may not be discarded. Anything else in a pipeline is out of scope.
"""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"

#: `tool.py | something`, where the tool is ours and is not the last command.
OUR_TOOL_PIPED = re.compile(r"tools/[\w.]+\.py\b[^\n|]*\|")


def _run_steps() -> list[tuple[str, str, str]]:
    """(workflow, step name, run body) for every step that runs a shell."""
    steps = []
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        for job_name, job in (document.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                body = step.get("run")
                if body:
                    steps.append(
                        (
                            f"{workflow.name}:{job_name}",
                            step.get("name") or "<unnamed>",
                            body,
                        )
                    )
    return steps


def _has_pipefail(body: str) -> bool:
    return "pipefail" in body


def test_the_scan_finds_workflow_steps():
    """Guard: an empty scan makes every assertion below vacuous, and these
    files move around."""
    steps = _run_steps()

    assert len(steps) > 20, f"only found {len(steps)} run steps"


def test_no_workflow_pipes_one_of_our_tools_into_anything():
    """The tool's exit code is the reason the step exists."""
    offenders = [
        f"{where} :: {name} :: {line.strip()}"
        for where, name, body in _run_steps()
        for line in body.splitlines()
        if OUR_TOOL_PIPED.search(line) and not _has_pipefail(body)
    ]

    assert offenders == [], (
        "a tools/ script piped into another command reports that command's "
        "exit status, not its own. Redirect to a file and read it back, or "
        "set `pipefail` in the step:\n  " + "\n  ".join(offenders)
    )


def test_the_pattern_would_catch_the_shape_it_is_written_for():
    """Teeth-check. The regex is the whole test, so it is exercised against
    the line that was actually there before this was written."""
    was_live = "          python tools/check_prose.py | tee prose-quality.md"

    assert OUR_TOOL_PIPED.search(was_live)


@pytest.mark.parametrize(
    "line",
    [
        "python tools/check_prose.py > prose-quality.md",
        'cat prose-quality.md >> "$GITHUB_STEP_SUMMARY"',
        'echo "${SHA}  ${archive}" | sha256sum --check',
        "label=$(echo \"$requirements\" | tr '/' '-')",
    ],
    ids=["redirected", "no tool", "checksum last", "echo into tr"],
)
def test_it_does_not_fire_on_the_safe_shapes(line: str):
    """Non-vacuity in the other direction: a rule that flagged everything
    would pass the test above only by being useless.

    The last two are the pipes that remain in these workflows. They are safe
    because the command that can fail is the final one, so its status is the
    step's.
    """
    assert not OUR_TOOL_PIPED.search(line)


def test_the_prose_report_is_still_published():
    """Guard against fixing the pipe by deleting the step. The report has to
    reach the job summary, which is the reason it runs at all."""
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")

    assert "check_prose.py" in ci
    assert "GITHUB_STEP_SUMMARY" in ci
