"""`--plan` must not report success for a config the run rejects.

Three code paths answer "can this config run?" -- `--validate-config`,
`doctor -c`, and `--plan`. The first two were made to share
`collect_config_issues`. `--plan` was not, and it disagreed with both:

    lydite -c bad.yaml --plan             exit 0
    lydite -c bad.yaml                    exit 1
    lydite -c bad.yaml --validate-config  exit 1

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
        [sys.executable, "-m", "lydite", "-c", str(config), *flags],
        capture_output=True,
        timeout=300,
    ).returncode


@pytest.mark.parametrize("flags", [(), ("--plan",), ("--validate-config",)])
def test_a_config_naming_an_unknown_scope_is_rejected_by_every_path(flags, tmp_path):
    assert _exit_code(_write(tmp_path, "not_a_scope"), *flags) != 0, (
        f"lydite {' '.join(flags)} accepted a config the other paths reject"
    )


@pytest.mark.parametrize("flags", [(), ("--plan",), ("--validate-config",)])
def test_a_valid_config_is_accepted_by_every_path(flags, tmp_path):
    """The other direction: sharing the check must not reject working configs."""
    assert _exit_code(_write(tmp_path, "table"), *flags) == 0
