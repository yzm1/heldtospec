"""The schema check `heldtospec infer` writes must be able to fail.

`infer` emits an `inferred_schema_check` task running `schema_match` with the
observed dtypes. It emitted no threshold, so the metric computed a verdict that
nothing acted on. `schema_match` returns 1.0 when every expected column is
present with a matching type and 0.0 otherwise - its own docstring prescribes
`min: 1.0` - and an ungated 0.0 exits 0.

Demonstrated end to end: infer a config from an Int64/Float64 dataset, point it
at data whose columns have all become strings, and the run scored **0.0** with
details reading `amount: expected Float64, got String` - a total schema mismatch,
correctly detected - and still exited 0.

This is the gap finding 472 missed. That finding asserted inferred configs are
not vacuous, and verified it with null and range degradation. Both of those were
genuinely gated; the schema half was not, and no test covered it. A sweep is only
as good as the degradations it tries.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    import polars as pl

    base = tmp_path_factory.mktemp("schemagate")
    typed = base / "typed.parquet"
    pl.DataFrame(
        {"id": list(range(1, 101)), "amount": [float(i % 50) + 1.0 for i in range(100)]}
    ).write_parquet(typed)

    # Same column names, every dtype changed to String.
    retyped = base / "retyped.parquet"
    pl.DataFrame(
        {"id": [str(i) for i in range(1, 101)], "amount": ["1.0"] * 100}
    ).write_parquet(retyped)

    config = base / "inferred.yaml"
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "infer", str(typed), "-o", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return base, config, typed, retyped


def _run(config):
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


def _retargeted(base, config, dataset, name):
    text = config.read_text(encoding="utf-8")
    original = [
        line.split("path:", 1)[1].strip()
        for line in text.splitlines()
        if "path:" in line
    ][0]
    out = base / name
    out.write_text(text.replace(original, str(dataset)), encoding="utf-8")
    return out


def test_the_config_emits_a_threshold_for_the_schema_check(workspace):
    """The defect stated directly: a check with no rule cannot fail."""
    import yaml

    _, config, _, _ = workspace
    parsed = yaml.safe_load(config.read_text(encoding="utf-8"))
    tasks = [t for t in parsed["validate"] if t["name"] == "inferred_schema_check"]
    assert tasks, "infer no longer emits a schema task"

    # Checked on *this task's* thresholds, not by grepping the file. The first
    # version asserted `"thresholds:" in text`, which passed against the unfixed
    # config because other tasks carry thresholds of their own - a test that
    # cannot fail for the reason it was written.
    thresholds = tasks[0].get("thresholds") or {}
    assert "schema_match" in thresholds, (
        f"the schema task has no rule for schema_match: {thresholds}"
    )
    assert thresholds["schema_match"].get("min") == 1.0


def test_matching_data_still_passes(workspace):
    """The premise, and the guard against over-gating: the data the config was
    inferred from must satisfy it."""
    _, config, _, _ = workspace
    exit_code, output = _run(config)
    assert exit_code == 0, output[-900:]


def test_a_changed_dtype_fails_the_run(workspace):
    base, config, _, retyped = workspace
    exit_code, _ = _run(_retargeted(base, config, retyped, "retyped.yaml"))
    assert exit_code != 0, (
        "every column changed dtype and the run passed; the schema check is "
        "computing a verdict nobody acts on"
    )


def test_the_failure_names_the_offending_columns(workspace):
    """A schema gate that fires without saying which column drifted leaves the
    reader to diff two schemas by hand."""
    base, config, _, retyped = workspace
    _, output = _run(_retargeted(base, config, retyped, "retyped2.yaml"))
    assert "schema_match" in output
    assert "amount" in output or "id" in output
