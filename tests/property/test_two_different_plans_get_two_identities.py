"""A `plan_id` must distinguish plans that differ, not merely repeat itself.

`test_plan_identity_survives_a_new_process.py` holds the other half: the same
config hashes the same across processes and hash seeds. That is reproducibility.
It says nothing about collisions, and a hash that returns one constant would
pass it completely.

Injectivity is the half that matters for what `plan_id` is used for. It is put
into `ValidationResult.metadata`, so it reaches the envelope a configured output
writes, and anything comparing two runs -- a cache, a "did the plan change"
check, an audit trail -- treats equal ids as the same work. Two different plans
sharing an id means a changed config is reported as unchanged.

`planning.py` is 774 lines and four test files import it, the lowest reach of
any large module here, which is why this is worth stating explicitly rather
than assuming.

Each case below changes exactly one thing about a config that a planner must
notice. They are enumerated rather than generated because the point is coverage
of *kinds* of difference -- source, dataset, scope, metric, column, threshold,
task name -- not volume.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import heldtospec.metrics  # noqa: F401 - registers the built-ins the configs name
from heldtospec.config.loader import ConfigLoader
from heldtospec.planning import build_execution_plan

BASE = """sources:
  - name: users
    files: [{{alias: main, path: {data}}}]
validate:
  - name: {task}
    dataset: users
    scope: {scope}
    checks: [{metric}]
{extra}"""


def _variants(data: Path, second: Path) -> dict[str, str]:
    """One config per meaningful difference, all otherwise identical."""
    default = dict(
        data=data,
        task="quality_checks",
        scope="each_column",
        metric="column_null_percentage",
        extra="",
    )
    return {
        "the baseline": BASE.format(**default),
        "a different source file": BASE.format(**{**default, "data": second}),
        "a different task name": BASE.format(**{**default, "task": "other_checks"}),
        # Not a scope change: `table` rejects a column metric at preflight and
        # `column_range` requires `scope_options`, both of which are the binding
        # checks working. The source alias varies instead -- every scope accepts
        # it, and the planner binds sources by alias.
        "a different source alias": BASE.format(**default).replace(
            "alias: main", "alias: primary"
        ),
        "a different metric": BASE.format(**{**default, "metric": "row_count"}),
        "an added threshold": BASE.format(
            **{
                **default,
                "extra": "    thresholds:\n      column_null_percentage: {max: 10.0}\n",
            }
        ),
        "a different threshold value": BASE.format(
            **{
                **default,
                "extra": "    thresholds:\n      column_null_percentage: {max: 20.0}\n",
            }
        ),
        "a second task appended": BASE.format(**default)
        + "  - name: extra_task\n    dataset: users\n    scope: table\n    checks: [row_count]\n",
    }


@pytest.fixture
def plans(tmp_path: Path) -> dict[str, str]:
    data = tmp_path / "data.csv"
    data.write_text("id,email\n1,a@b.c\n2,\n", encoding="utf-8")
    second = tmp_path / "other.csv"
    second.write_text("id,email\n1,z@y.x\n", encoding="utf-8")

    identities = {}
    for name, text in _variants(data, second).items():
        path = tmp_path / f"{abs(hash(name)) % 10**8}.yaml"
        path.write_text(text, encoding="utf-8")
        config = ConfigLoader().load_configs([path])
        identities[name] = build_execution_plan(
            config, degradation_mode="fail_fast"
        ).plan_id
    return identities


def test_there_are_variants_to_compare():
    """Guard: one config would make the comparison below vacuous."""
    assert len(_variants(Path("a.csv"), Path("b.csv"))) >= 7


def test_every_meaningful_difference_produces_a_different_identity(plans):
    collisions = {}
    for name, identity in plans.items():
        collisions.setdefault(identity, []).append(name)

    shared = {i: names for i, names in collisions.items() if len(names) > 1}

    assert not shared, (
        "these configs differ in something a planner must notice and share one "
        f"plan_id, so a cache or audit trail cannot tell them apart: {shared}"
    )


def test_the_identity_is_a_full_length_digest(plans):
    """A truncated id collides sooner than a full one, for no benefit."""
    for name, identity in plans.items():
        assert len(identity) == 64, f"{name}: plan_id is {len(identity)} chars"
        assert set(identity) <= set("0123456789abcdef"), name
