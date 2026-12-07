"""The mutation baseline is ratcheted, and the ratchet is proven able to fail.

A recorded mutation score is true of a module and the test paths it was
measured against, on the day it was taken. Change either and the number stays
in the baseline saying something it no longer knows.

Re-running mutation costs hours, so the freshness check hashes the inputs
instead. `tools/check_mutation_baseline.py`
reports which recorded scores no longer describe the tree, in milliseconds.

This file is where it runs: the suite runs on every gate, which is why the
ratchet is invoked from a test rather than only named in a workflow.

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
        "module": module.relative_to(REPO_ROOT).as_posix(),
        "killed": killed,
        "mutants": mutants,
        "driver": hashlib.sha256(
            (REPO_ROOT / "tools" / "mutate.py").read_bytes()
        ).hexdigest(),
        "survivors": [],
        "reach": [reach.relative_to(REPO_ROOT).as_posix()],
        "hashes": {
            path.relative_to(REPO_ROOT).as_posix(): hashlib.sha256(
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
        entry["hashes"][MODULE.relative_to(REPO_ROOT).as_posix()] = "0" * 64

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

        for state in ("current", "stale", "unreadable"):
            assert state in result.stdout

    def test_listing_names_each_entry(self, a_baseline):
        result = _run("--list", baseline=a_baseline(_entry(MODULE, REACH)))

        assert "output/base.py" in result.stdout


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
