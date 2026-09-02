"""`--plan` must not report success for a config the run rejects.

Three code paths answer "can this config run?" -- `--validate-config`,
`doctor -c`, and `--plan`. The first two were made to share
`collect_config_issues`. `--plan` was not, and it disagreed with both:

    heldtospec -c bad.yaml --plan             exit 0
    heldtospec -c bad.yaml                    exit 1
    heldtospec -c bad.yaml --validate-config  exit 1

on a config whose task named a scope that does not exist. `DryRunExecutor`
skipped config-level checks deliberately -- the comment read "implicit in
having the object", on the reasoning that a loaded `RootConfig` is
structurally valid. Pydantic validates the shape, not whether the names
inside it resolve.

A preview that says "fine" about a config which immediately fails is worse
than no preview: it is the command someone runs *because* they are unsure.
"""

import subprocess
import sys
from pathlib import Path

import pytest


def _write(tmp_path: Path, scope: str) -> Path:
    (tmp_path / "data.csv").write_text("id,name\n1,ada\n2,grace\n")
    config = tmp_path / "config.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {tmp_path / "data.csv"}}}]
validate:
  - name: t
    dataset: s
    scope: {scope}
    checks: [row_count]
"""
    )
    return config


def _exit_code(config: Path, *flags: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        capture_output=True,
        timeout=300,
    ).returncode


@pytest.mark.parametrize("flags", [(), ("--plan",), ("--validate-config",)])
def test_a_config_naming_an_unknown_scope_is_rejected_by_every_path(flags, tmp_path):
    assert _exit_code(_write(tmp_path, "not_a_scope"), *flags) != 0, (
        f"heldtospec {' '.join(flags)} accepted a config the other paths reject"
    )


@pytest.mark.parametrize("flags", [(), ("--plan",), ("--validate-config",)])
def test_a_valid_config_is_accepted_by_every_path(flags, tmp_path):
    """The other direction: sharing the check must not reject working configs."""
    assert _exit_code(_write(tmp_path, "table"), *flags) == 0


# The column case is different from the scope case above, and the difference
# is the point. A scope name can be checked without touching data, so all
# three paths must agree on it. A *column* name cannot: `--validate-config`
# documents that it does not read data files, and keeps that promise by
# validating tasks against an empty schema map.
#
# `--plan` does read sources -- it already calls `validate_data_source`, which
# hands back a schema -- and was throwing that schema away. So a task naming a
# column that does not exist planned cleanly and failed at run time.


def _write_column_config(tmp_path: Path, column: str) -> Path:
    (tmp_path / "data.csv").write_text("id,name,value\n1,ada,5\n")
    config = tmp_path / "config.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {tmp_path / "data.csv"}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    column_metrics:
      - cols: [{column}]
        metrics: [column_mean]
"""
    )
    return config


def test_plan_rejects_a_column_that_does_not_exist(tmp_path):
    config = _write_column_config(tmp_path, "no_such_column")

    assert _exit_code(config, "--plan") != 0, (
        "--plan accepted a task naming a column the source does not have; the "
        "run rejects it"
    )
    assert _exit_code(config) != 0


def test_plan_accepts_a_column_that_does_exist(tmp_path):
    config = _write_column_config(tmp_path, "value")

    assert _exit_code(config, "--plan") == 0
    assert _exit_code(config) == 0


def test_validate_config_stays_schema_blind(tmp_path):
    """It must keep its own promise rather than becoming a second `--plan`.

    Reading the source here would make `--validate-config` slower and would
    contradict what it prints: "Data files were not read; use --validate to
    check them." The right answer is that it cannot know, not that it guesses.
    """
    config = _write_column_config(tmp_path, "no_such_column")

    assert _exit_code(config, "--validate-config") == 0


# `scope_options` column references were checked nowhere until the run.
# `column_range: "nope,also_nope"` passed `--validate-config` *and* `--plan`,
# then failed with exit 4 -- a metric error, for what is a configuration
# mistake. The option's *shape* was already validated (`_validated_column_range`
# records `column_range: amount` having passed with exit 0 once); its column
# *names* were only looked at during slice generation.
#
# The fix went where the mechanism already was. Every scope implements
# `validate_options_against_schema`, and the two range-slicing scopes were
# implementing it as a type check with `_available_columns` deliberately
# unused. Nothing new is declared; the existing hook now answers the question.


def _write_range_config(tmp_path: Path, column_range: str) -> Path:
    (tmp_path / "data.csv").write_text("id,name,value\n1,ada,5\n2,bob,7\n")
    config = tmp_path / "config.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {tmp_path / "data.csv"}}}]
validate:
  - name: t
    dataset: s
    scope: column_range
    scope_options: {{column_range: "{column_range}"}}
    checks: [column_mean]
"""
    )
    return config


def test_a_column_range_naming_absent_columns_is_rejected_before_the_run(tmp_path):
    config = _write_range_config(tmp_path, "nope,also_nope")

    assert _exit_code(config, "--plan") != 0, (
        "--plan accepted a column_range naming columns the source lacks"
    )


def test_that_range_is_a_config_error_rather_than_a_metric_error(tmp_path):
    """Exit 1, not 4.

    It used to reach slice generation and be reported as a metric failure,
    which said the data was at fault for a mistake in the config. Validating
    the option at planning time makes it a configuration error, which is what
    it is.
    """
    config = _write_range_config(tmp_path, "nope,also_nope")

    assert _exit_code(config) == 1


def test_a_valid_column_range_still_runs(tmp_path):
    config = _write_range_config(tmp_path, "id,value")

    assert _exit_code(config, "--plan") == 0
    assert _exit_code(config) == 0
