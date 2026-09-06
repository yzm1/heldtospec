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
    """A baseline entry naming real paths, as the driver would write it.

    The driver's own hash is included because the checker treats an entry
    without one as stale: a score whose instrument is unknown cannot be
    trusted, and every entry the current driver writes carries it.
    """
    return {
        "module": str(module.relative_to(REPO_ROOT)),
        "killed": killed,
        "mutants": mutants,
        "driver": hashlib.sha256(
            (REPO_ROOT / "tools" / "mutate.py").read_bytes()
        ).hexdigest(),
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

    def test_an_entry_that_does_not_say_which_driver_took_it_is_stale(self, a_baseline):
        """A score whose instrument is unknown cannot be trusted.

        The driver counts as an input: a version that scored expired mutants
        as killed produced wrong numbers while the module and its reach were
        untouched. An entry written before the driver was hashed cannot be
        distinguished from one written by that version, so it is stale.
        """
        entry = _entry(MODULE, REACH)
        del entry["driver"]

        result = _run(baseline=a_baseline(entry))

        assert result.returncode == 1
        assert "mutate.py" in result.stderr

    def test_an_entry_from_a_different_driver_is_stale_too(self, a_baseline):
        entry = _entry(MODULE, REACH)
        entry["driver"] = "0" * 64

        result = _run(baseline=a_baseline(entry))

        assert result.returncode == 1
        assert "mutate.py" in result.stderr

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


class TestWhichRowsCountAsAScore:
    """The rule that reads `docs/TESTING_STRATEGY.md`, checked by hand.

    That document carries three tables whose first cell is a backticked `.py`
    name, and only one of them is a score:

        the score table   | `errors.py` | 31/52 | **52/52** | none |
        a risk table      | `document.py` | 316 | 2 | JSON path validation |
        a tool audit      | `check_todos.py` | yes -- a seeded TODO | ... |

    Matching the name alone reported all three, so the checker written to make
    findings visible produced six of its own. Requiring a `killed/total`
    figure fixed that and dropped a real row naming three modules in one cell,
    turning false positives into false negatives -- the worse direction, and
    the one that reads as "nothing to see".

    Neither error was visible from the rule. Both were visible from running it
    against the file and reading the difference, which is why this fixture is
    written out by hand rather than sampled from the document: a rule checked
    only against the input it was tuned on is a rule checked against itself.
    """

    FIXTURE = """
| Module | Before | Now | Survivors |
|---|---|---|---|
| `errors.py` | 31/52 (59.6%) | **52/52 (100%)** | none |
| `output/slack.py`, `teams.py`, `email.py` | 69/107 | **107/107** | siblings |

| Module | Lines | Reach | Risk |
|---|---|---|---|
| `document.py` | 316 | 2 | JSON path validation |

| Tool | Fails | Enumerates | Could not look |
|---|---|---|---|
| `check_todos.py` | yes -- a seeded TODO | file:line | no |
"""

    def _claimed(self, monkeypatch, tmp_path) -> set[str]:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "baseline_checker", REPO_ROOT / "tools" / "check_mutation_baseline.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        strategy = tmp_path / "STRATEGY.md"
        strategy.write_text(self.FIXTURE, encoding="utf-8")
        monkeypatch.setattr(module, "STRATEGY", strategy)
        return module._modules_the_strategy_claims()

    def test_a_scored_row_is_a_claim(self, monkeypatch, tmp_path):
        assert "errors.py" in self._claimed(monkeypatch, tmp_path)

    def test_every_module_in_a_shared_cell_is_claimed(self, monkeypatch, tmp_path):
        """The row that the first correction dropped."""
        claimed = self._claimed(monkeypatch, tmp_path)

        assert {"output/slack.py", "teams.py", "email.py"} <= claimed

    def test_a_row_with_no_score_is_not_a_claim(self, monkeypatch, tmp_path):
        """The risk table names modules and scores none of them."""
        assert "document.py" not in self._claimed(monkeypatch, tmp_path)

    def test_a_tool_in_the_audit_table_is_not_a_module(self, monkeypatch, tmp_path):
        assert "check_todos.py" not in self._claimed(monkeypatch, tmp_path)

    def test_the_fixture_contains_all_three_shapes(self):
        """Non-vacuity: a fixture with only score rows would pass every
        exclusion above by having nothing to exclude."""
        assert self.FIXTURE.count("| Module |") == 2
        assert "| Tool |" in self.FIXTURE
        assert "316" in self.FIXTURE, "the risk row"


class TestAMutantThatExpiredIsNotEvidence:
    """A timeout is "could not look", and the driver used to call it a kill.

    `tools/mutate.py` runs each mutant against the reach with a limit and
    treats an expiry as a detected change, which is right for a mutant that
    causes a hang. It is wrong when the *reach itself* runs near the limit:
    then every mutant expires, every expiry counts as a kill, and the run
    reports a perfect score it never took.

    That happened. `history/store.py` returned 6 of 6 against a reach that
    takes 379 seconds under a fixed 300-second limit -- a measurement of
    nothing, indistinguishable from a real result. Re-measured with a limit
    derived from the reach it is genuinely 6 of 6, so the number was right by
    luck; the point is that nothing could have said which.

    The limit is now four times the unmutated reach with a floor, expiries are
    counted and reported separately, and a run with any expiry refuses to be
    recorded -- an upper bound must not enter the baseline as a measurement.
    """

    TOOL = REPO_ROOT / "tools" / "mutate.py"
    TARGET = "src/heldtospec/output/base.py"
    REACH = [
        "tests/unit/test_output_file_permissions.py",
        "tests/unit/test_output_registration_is_complete.py",
    ]

    def _run(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.TOOL), self.TARGET, *self.REACH, *extra],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=900,
        )

    def test_a_limit_below_the_reach_is_announced(self):
        """The score is still printed -- it is an upper bound and may be
        useful -- but it is no longer presented as a measurement."""
        result = self._run("--timeout", "1")

        assert "counted as killed without evidence" in result.stderr
        assert "upper bound" in result.stderr

    def test_such_a_run_will_not_be_recorded(self):
        """The baseline is evidence. An upper bound entering it as a score is
        the same defect one level up."""
        result = self._run("--timeout", "1", "--record")

        assert result.returncode == 2
        assert "refusing to record" in result.stderr

    def test_a_run_that_finishes_says_nothing_about_timeouts(self):
        """Non-vacuity: the warning must be about expiry, not printed always."""
        result = self._run()

        assert "without evidence" not in result.stderr
        assert "SCORE" in result.stdout

    def test_the_limit_is_reported_before_the_run(self):
        """So a reader can see the margin rather than assume one."""
        result = self._run()

        assert "reach runs in" in result.stdout
        assert "per-mutant limit" in result.stdout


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
