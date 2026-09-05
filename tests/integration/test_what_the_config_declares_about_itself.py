"""What a config says about itself, and where that goes.

`metadata:` is a documented config block -- name, version, description,
author, environment, tags, and a free-form `custom` dict. `ConfigMetadata`'s
own docstring says it is "for documentation and tooling purposes".

No tooling can see it. Measured end to end below: none of the seven fields
reaches the canonical envelope, the tabular writers, or stdout. The envelope
does have a `metadata` key, which makes this easy to assume otherwise -- but
that key holds *run* metadata (timestamp, duration, version, counts, run id),
and the only thing identifying the configuration is `config_identity`, a bare
sha256. A consumer reading the envelope in CI can prove two runs used the same
config and cannot tell which config, which version of it, or which environment
it was written for.

This is the *declared but unreachable* shape, which is the fourth most common
defect recorded in this project's history and the hardest to see: the config
validates, the run passes, and nothing warns that the block did nothing. It
cannot be caught by sweeping field names for references -- `.name` and
`.version` occur all over `src/` for unrelated reasons, so a name-based sweep
returns a confident false negative. It has to be asked of the output.

Whether the envelope should carry it is a schema decision, so these tests pin
what happens today rather than assert what should. Each is written to fail
with an explanation the moment the answer changes.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

CONFIG = """
metadata:
  name: nightly-orders-gate
  version: "2.1"
  description: Checks the orders feed before the warehouse load
  author: data-platform-team
  environment: prod
  tags: [nightly, critical]
  custom:
    ticket: DATA-4471
sources:
  - name: s
    files:
      - alias: m
        path: d.csv
validate:
  - name: t
    dataset: s
    scope: table
    checks: [row_count]
outputs:
  - type: json
    path: envelope.json
"""

#: Every value the config declares about itself, and none of them appear.
DECLARED = [
    "nightly-orders-gate",
    "2.1",
    "Checks the orders feed before the warehouse load",
    "data-platform-team",
    "prod",
    "nightly",
    "DATA-4471",
]


@pytest.fixture
def run(tmp_path):
    (tmp_path / "d.csv").write_text("id,v\n1,10\n2,20\n")
    (tmp_path / "c.yaml").write_text(CONFIG)

    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "c.yaml"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    return completed, tmp_path


def test_the_run_succeeds_and_writes_its_envelope(run):
    """The premise: nothing here is failing, which is what makes it quiet."""
    _, tmp_path = run

    envelope = json.loads((tmp_path / "envelope.json").read_text())
    assert envelope["schema_version"]
    assert envelope["total_results"] == 1


def test_the_envelope_identifies_the_config_only_by_hash(run):
    """`config_identity` proves sameness and communicates nothing else."""
    _, tmp_path = run

    envelope = json.loads((tmp_path / "envelope.json").read_text())
    identity = envelope["config_identity"]

    assert isinstance(identity, str)
    assert len(identity) == 64 and set(identity) <= set("0123456789abcdef"), identity


def test_the_metadata_key_holds_run_facts_not_config_facts(run):
    """The key that looks like it would carry this, and does not."""
    _, tmp_path = run

    metadata = json.loads((tmp_path / "envelope.json").read_text())["metadata"]

    assert {"timestamp", "duration_seconds", "heldtospec_version"} <= set(metadata)
    assert not ({"name", "author", "environment", "tags"} & set(metadata))


@pytest.mark.parametrize("declared", DECLARED)
def test_nothing_the_config_declares_about_itself_is_published(run, declared):
    """Characterization, and the tests here to delete when this changes.

    A consumer wanting "which config version produced this result" has no
    answer today. If that becomes available, this fails and should be
    replaced by a test asserting where the value appears.
    """
    completed, tmp_path = run
    envelope = (tmp_path / "envelope.json").read_text()

    assert declared not in envelope, (
        f"{declared!r} now reaches the envelope -- good. Replace this test "
        "with one asserting where it appears and under which key."
    )
    assert declared not in completed.stdout
