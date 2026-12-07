"""A validator is told which task produced the value it is judging.

`validate_results` built the context from `column`, `source` and `scope` and
left out the task, although every result row the evaluator hands it carries
`task_name`. A validator that keeps state per metric had nothing to key on but
the metric: `examples/custom_validators/drift.py` reads
`context.get("task_name", "unknown")`, so every baseline it stored was
`unknown::<metric>`, and two tasks running the same metric overwrote each
other's history.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import heldtospec
from heldtospec.validation.validators import (
    ValidationOutcome,
    get_default_validator_registry,
    register_validator,
    validate_results,
)


class _Recorder:
    """Passes everything and remembers each context it was shown."""

    seen: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return "record_context"

    def validate(
        self, metric_name: str, value: Any, context: dict[str, Any]
    ) -> ValidationOutcome:
        type(self).seen.append(dict(context))
        return ValidationOutcome.passed()


def test_the_context_carries_each_rows_task_name() -> None:
    results = [
        {"task_name": "orders", "metric": "row_count", "value": 10},
        {"task_name": "customers", "metric": "row_count", "value": 20},
    ]
    _Recorder.seen = []

    validate_results(results, {"row_count": _Recorder()})

    assert [c.get("task_name") for c in _Recorder.seen] == ["orders", "customers"]


def test_a_row_without_a_task_leaves_the_key_out() -> None:
    """Absent, not None, so `context.get("task_name", default)` still works."""
    _Recorder.seen = []

    validate_results([{"metric": "row_count", "value": 1}], {"row_count": _Recorder()})

    assert "task_name" not in _Recorder.seen[0]


def test_two_tasks_with_the_same_metric_are_told_apart_in_a_real_run(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data.csv"
    data.write_text("id\n1\n2\n")
    config = tmp_path / "config.yaml"
    config.write_text(
        f"""
sources:
  - name: ds
    files:
      - alias: d
        path: {data.as_posix()}
validate:
  - name: first_task
    dataset: ds
    scope: table
    checks: [row_count]
    validators:
      row_count: {{type: record_context_e2e}}
  - name: second_task
    dataset: ds
    scope: table
    checks: [row_count]
    validators:
      row_count: {{type: record_context_e2e}}
"""
    )
    _Recorder.seen = []
    register_validator("record_context_e2e")(_Recorder)
    try:
        result = heldtospec.validate(config)
    finally:
        get_default_validator_registry().unregister("record_context_e2e")

    assert result.exit_code == 0
    keys = {f"{c.get('task_name', 'unknown')}::row_count" for c in _Recorder.seen}
    assert keys == {"first_task::row_count", "second_task::row_count"}
