"""A plan identity must be the same in a second process, not just a second call.

`plan_id` is a sha256 over a JSON fingerprint of the plan, and it is published:
`runner.py` puts it in `ValidationResult.metadata`, so it reaches the canonical
envelope a configured output writes. Anything comparing two runs -- a cache, a
"did the plan change" check, an audit trail -- rests on it being reproducible.

`test_same_inputs_produce_the_same_plan_identity` builds two plans and compares
them inside one interpreter. That cannot see the two ways this hash could drift
between machines:

* the fingerprint is serialised with `default=str`, so any value JSON cannot
  encode is stringified -- and an object without `__repr__` stringifies to its
  memory address;
* `sort_keys=True` fixes dict order but not the iteration order of a set, which
  varies with `PYTHONHASHSEED` between processes.

Both are absent today, measured rather than assumed: four seeds produce one
digest. This holds that, in the only place it can be observed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PLAN_SCRIPT = """
from pathlib import Path

import heldtospec.metrics  # registers the built-ins the config names

from heldtospec.config.loader import ConfigLoader
from heldtospec.planning import build_execution_plan

config = ConfigLoader().load_configs([Path({path!r})])
print(build_execution_plan(config, degradation_mode="fail_fast").plan_id)
"""

CONFIG = """
sources:
  - name: users
    files: [{{alias: main, path: data.csv}}]
validate:
  - name: quality_checks
    dataset: users
    scope: each_column
    checks: [{checks}]
outputs:
  - {{type: json, path: out.json}}
  - {{type: csv, path: out.csv}}
"""


def _plan_id(config_path: Path, seed: str) -> str:
    completed = subprocess.run(
        [sys.executable, "-c", PLAN_SCRIPT.format(path=str(config_path))],
        cwd=str(config_path.parent),
        capture_output=True,
        text=True,
        timeout=300,
        env={**__import__("os").environ, "PYTHONHASHSEED": seed},
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    return completed.stdout.strip().splitlines()[-1]


def _workspace(tmp_path: Path, checks: str) -> Path:
    (tmp_path / "data.csv").write_text("id,email\n1,a@b.c\n2,\n", encoding="utf-8")
    config = tmp_path / f"{abs(hash(checks)) % 10**8}.yaml"
    config.write_text(CONFIG.format(checks=checks), encoding="utf-8")
    return config


def test_the_same_config_hashes_the_same_under_a_different_hash_seed(tmp_path):
    config = _workspace(tmp_path, "column_null_percentage")

    first = _plan_id(config, "0")
    second = _plan_id(config, "12345")

    assert first == second, (
        "the plan identity changed between two processes with different "
        f"PYTHONHASHSEED values ({first} vs {second}). Something in the "
        "fingerprint serialises unstably -- a set's iteration order, or an "
        "object reaching `default=str` and stringifying to its address."
    )


def test_a_changed_config_hashes_differently(tmp_path):
    """A stable identity that never moves would be worse than none."""
    one = _workspace(tmp_path, "column_null_percentage")
    two = _workspace(tmp_path, "column_null_percentage, column_uniqueness_percentage")

    assert _plan_id(one, "0") != _plan_id(two, "0")
