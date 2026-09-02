"""`heldtospec diff --exit-code` must not report a broken path as "data changed".

`--exit-code` follows `git diff --exit-code`: 0 when the datasets match, 1 when
they differ, so CI has something to gate on. Failures returned **1 as well**, so
the two were indistinguishable and

    heldtospec diff old.parquet new.parquet --exit-code || echo "data changed"

printed "data changed" when the path was simply wrong. The flag exists to be
branched on, which is exactly what makes the collision costly.

`git` keeps them apart for the same reason, and heldtospec's own convention already
answers what a load failure should be: all six data loaders exit 2 for a missing
file (finding 464). Failures now exit 2, leaving 1 to mean what the flag says it
means.

The rest of the `diff` sweep found nothing. `--exit-code` is correct in all three
directions, and `--schema-only` genuinely changes the verdict rather than being
decoration: for one pair whose values differ but whose schemas match, the full
comparison reports a difference and `--schema-only` does not.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def datasets(tmp_path_factory):
    import polars as pl

    base = tmp_path_factory.mktemp("diff")
    pl.DataFrame({"id": [1, 2, 3], "v": [1.0, 2.0, 3.0]}).write_parquet(
        base / "a.parquet"
    )
    pl.DataFrame({"id": [1, 2, 3], "v": [1.0, 2.0, 3.0]}).write_parquet(
        base / "identical.parquet"
    )
    pl.DataFrame({"id": [1, 2, 3], "v": [1.0, 2.0, 9.0]}).write_parquet(
        base / "values_differ.parquet"
    )
    pl.DataFrame({"id": [1, 2, 3], "w": [1.0, 2.0, 3.0]}).write_parquet(
        base / "schema_differs.parquet"
    )
    (base / "unreadable.parquet").write_text("not,a,parquet\n", encoding="utf-8")
    return base


def _diff(datasets, other, *flags):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "diff",
            str(datasets / "a.parquet"),
            str(datasets / other),
            *flags,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=200,
    )
    return completed.returncode, completed.stdout + completed.stderr


def test_identical_datasets_exit_zero(datasets):
    assert _diff(datasets, "identical.parquet", "--exit-code")[0] == 0


@pytest.mark.parametrize("other", ["values_differ.parquet", "schema_differs.parquet"])
def test_differing_datasets_exit_one(other, datasets):
    """The premise: 1 has to mean "differs", or the collision below is not a
    collision."""
    assert _diff(datasets, other, "--exit-code")[0] == 1


@pytest.mark.parametrize("other", ["absent.parquet", "unreadable.parquet"])
def test_a_load_failure_does_not_look_like_a_difference(other, datasets):
    exit_code, _ = _diff(datasets, other, "--exit-code")
    assert exit_code == 2, (
        f"a failure to read {other} exited {exit_code}; 1 is indistinguishable "
        "from 'the datasets differ'"
    )


def test_the_three_outcomes_are_all_distinct(datasets):
    """Stated as the property a caller actually needs: same, differs and broken
    must be three answers, not two."""
    same, _ = _diff(datasets, "identical.parquet", "--exit-code")
    differs, _ = _diff(datasets, "values_differ.parquet", "--exit-code")
    broken, _ = _diff(datasets, "absent.parquet", "--exit-code")
    assert len({same, differs, broken}) == 3, (same, differs, broken)


def test_a_failure_is_reported_without_the_flag_too(datasets):
    """Without `--exit-code` a difference is *not* an error, so 0 is right for
    it - but a broken path still has to be non-zero."""
    differs, _ = _diff(datasets, "values_differ.parquet")
    broken, _ = _diff(datasets, "absent.parquet")
    assert differs == 0
    assert broken == 2


def test_schema_only_actually_narrows_the_comparison(datasets):
    """A flag that never changes the verdict is decoration. This pair differs in
    values and agrees in schema, which is the case that separates them."""
    full, _ = _diff(datasets, "values_differ.parquet", "--exit-code")
    schema_only, _ = _diff(
        datasets, "values_differ.parquet", "--exit-code", "--schema-only"
    )
    assert full == 1
    assert schema_only == 0


def test_schema_only_still_catches_a_schema_change(datasets):
    """Over-narrowing would be its own defect."""
    exit_code, _ = _diff(
        datasets, "schema_differs.parquet", "--exit-code", "--schema-only"
    )
    assert exit_code == 1
