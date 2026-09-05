"""The mutation baseline is ratcheted, and the ratchet is proven able to fail.

`docs/TESTING_STRATEGY.md` names a mutation score as the exit criterion for
this work, and `docs/OBLIGATION_SURVEY.md` records the gap that leaves
(**X1**): the criterion is generated from the code, and nothing re-evaluates
it. A score is true of a module and the test paths it was measured against, on
the day it was taken. Change either and the number stays on the page saying
something it no longer knows.

Re-running mutation costs hours, so the freshness check hashes the inputs
instead -- the cost asymmetry X2 asks for. `tools/check_mutation_baseline.py`
reports which recorded scores no longer describe the tree, in milliseconds.

This file is where it runs. That matters more than where it sits: this
repository's workflows have never fired and its pre-commit hooks are
configured and not installed, so a checker named only in those would be
"wired" and would never have evaluated anything. The suite runs on every gate,
which is why the ratchet is invoked from a test.

**Teeth-checked here, not merely described.** Each of the three outcomes is
produced deliberately against a temporary baseline and the checker is watched
going red. A checker that cannot tell "found nothing" from "could not look" is
the failure mode that hides, so the unreadable case is exercised as its own
row rather than folded into staleness.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECKER = REPO_ROOT / "tools" / "check_mutation_baseline.py"
BASELINE = REPO_ROOT / "mutation-baseline.json"


def _run(*arguments: str, baseline: Path | None = None) -> subprocess.CompletedProcess:
    """Run the checker, optionally against a substituted baseline.

    The substitution is a file swap rather than a flag, because the checker
    reads a fixed path -- and a flag added only for testing would mean the
    tested configuration is not the shipped one.
    """
    saved = BASELINE.read_bytes() if BASELINE.exists() else None
    if baseline is not None:
        BASELINE.write_bytes(baseline.read_bytes())
    try:
        return subprocess.run(
            [sys.executable, str(CHECKER), *arguments],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        if baseline is not None:
            if saved is None:
                BASELINE.unlink(missing_ok=True)
            else:
                BASELINE.write_bytes(saved)


def _entry(module: Path, reach: Path, *, killed: int = 6, mutants: int = 6) -> dict:
    return {
        "module": str(module.relative_to(REPO_ROOT)),
        "killed": killed,
        "mutants": mutants,
        "survivors": [],
        "reach": [str(reach.relative_to(REPO_ROOT))],
        "hashes": {
            str(path.relative_to(REPO_ROOT)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in (module, reach)
        },
        "measured_at": "2026-01-01",
    }


@pytest.fixture
def a_baseline(tmp_path):
    """Build a baseline file naming real repository paths."""

    def build(*entries: dict) -> Path:
        path = tmp_path / "baseline.json"
        path.write_text(json.dumps(list(entries), indent=2), encoding="utf-8")
        return path

    return build


MODULE = REPO_ROOT / "src" / "heldtospec" / "output" / "base.py"
REACH = REPO_ROOT / "tests" / "unit" / "test_output_file_permissions.py"


class TestTheCheckerIsProvenAbleToFail:
    """Each outcome produced on purpose, and watched going red."""

    def test_an_entry_matching_the_tree_passes(self, a_baseline):
        result = _run(baseline=a_baseline(_entry(MODULE, REACH)))

        assert result.returncode == 0, result.stderr
        assert "1 current" in result.stdout

    def test_a_changed_module_is_reported_stale(self, a_baseline, tmp_path):
        """The hash is of the file's bytes, so any edit moves it. Simulated by
        recording a hash that cannot match rather than by editing a tracked
        file, which would leave the working tree dirty if this test failed
        part way."""
        entry = _entry(MODULE, REACH)
        entry["hashes"][str(MODULE.relative_to(REPO_ROOT))] = "0" * 64

        result = _run(baseline=a_baseline(entry))

        assert result.returncode == 1
        assert "stale" in result.stderr
        assert "output/base.py" in result.stderr

    def test_a_changed_test_is_reported_stale_too(self, a_baseline):
        """A score is a function of the reach as much as of the module. A
        deleted assertion changes what the number means without touching the
        source at all, and that is the likelier of the two edits."""
        entry = _entry(MODULE, REACH)
        entry["hashes"][str(REACH.relative_to(REPO_ROOT))] = "0" * 64

        result = _run(baseline=a_baseline(entry))

        assert result.returncode == 1
        assert "test_output_file_permissions.py" in result.stderr

    def test_a_vanished_path_is_reported_as_unreadable_not_clean(self, a_baseline):
        """The clause that hides. A checker handed an input it cannot evaluate
        must not answer the way it answers for a clean tree."""
        entry = _entry(MODULE, REACH)
        entry["hashes"]["src/heldtospec/does_not_exist.py"] = "0" * 64

        result = _run(baseline=a_baseline(entry))

        assert result.returncode == 1
        assert "unreadable" in result.stderr
        assert "does_not_exist.py" in result.stderr

    def test_unreadable_and_stale_are_distinguishable(self, a_baseline):
        """Both fail, and a reader has to know which: one needs a re-run, the
        other needs the entry fixing."""
        stale = _entry(MODULE, REACH)
        stale["hashes"][str(MODULE.relative_to(REPO_ROOT))] = "0" * 64
        gone = _entry(MODULE, REACH)
        gone["module"] = "src/heldtospec/gone.py"
        gone["hashes"] = {"src/heldtospec/gone.py": "0" * 64}

        result = _run(baseline=a_baseline(stale, gone))

        assert "1 stale" in result.stdout
        assert "1 unreadable" in result.stdout


class TestItEnumeratesRatherThanAnswering:
    """A boolean cannot be acted on; a list can."""

    def test_the_summary_counts_every_state(self, a_baseline):
        result = _run(baseline=a_baseline(_entry(MODULE, REACH)))

        for state in ("current", "stale", "unreadable", "unrecorded"):
            assert state in result.stdout

    def test_listing_names_each_entry(self, a_baseline):
        result = _run("--list", baseline=a_baseline(_entry(MODULE, REACH)))

        assert "output/base.py" in result.stdout

    def test_a_module_scored_in_prose_with_no_entry_is_named(self, a_baseline):
        """The gap this checker exists to make visible: a number on the page
        that nothing can re-derive."""
        result = _run(baseline=a_baseline(_entry(MODULE, REACH)))

        assert "unrecorded" in result.stdout
        assert "no baseline entry" in result.stdout


class TestTheShippedBaseline:
    """The real file, checked as it stands."""

    def test_it_is_valid_json_and_a_list_of_entries(self):
        entries = json.loads(BASELINE.read_text(encoding="utf-8"))

        assert isinstance(entries, list)
        assert entries, "an empty baseline makes the ratchet vacuous"

    def test_every_entry_carries_what_a_re_run_needs(self):
        for entry in json.loads(BASELINE.read_text(encoding="utf-8")):
            assert entry["reach"], f"{entry['module']} records no reach"
            assert entry["hashes"], f"{entry['module']} records no hashes"
            assert set(entry["hashes"]) == {entry["module"], *entry["reach"]}, (
                f"{entry['module']}'s hashes do not cover its reach"
            )

    def test_no_recorded_score_is_stale_right_now(self):
        """The ratchet itself, on the tree as it stands."""
        result = _run()

        assert result.returncode == 0, result.stderr
