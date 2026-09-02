"""`_repr_html_` must escape everything that came from outside.

`TaskResult._repr_html_` escaped `task_name` and `error` and then interpolated
the violation list raw:

    <li>{v.metric} ({v.column or 'table'}): {v.value} ...</li>

A violation's `column` is a column name read straight out of the data file, and
its `value` can be a metric's string output. A Parquet or CSV file with a header
of `<img src=x onerror="alert(1)">` therefore executed script in any notebook
that displayed the result. `RunResult._repr_html_` had the same gap in
`global_errors`, again beside correctly-escaped fields.

The inconsistency is the tell: the same method escaped two fields and not the
others, so this was an omission rather than a decision.
"""

import pytest

from heldtospec.results import ExecutionStatus, RunResult, TaskResult
from heldtospec.validation.thresholds import ThresholdViolation

PAYLOAD = '<img src=x onerror="alert(1)">'
ESCAPED = "&lt;img src=x onerror="


def _violation(**overrides):
    fields = dict(
        metric="m", column="c", value=1.0, threshold_type="max", threshold=0.0
    )
    fields.update(overrides)
    return ThresholdViolation(**fields)


@pytest.mark.parametrize(
    "field", ["metric", "column", "value", "threshold_type", "threshold"]
)
def test_every_violation_field_is_escaped(field):
    result = TaskResult(
        task_name="t",
        status=ExecutionStatus.FAILURE,
        violations=[_violation(**{field: PAYLOAD})],
    )
    rendered = result._repr_html_()
    assert PAYLOAD not in rendered, f"{field} rendered unescaped"
    assert ESCAPED in rendered, f"{field} did not reach the output at all"


def test_global_errors_are_escaped():
    result = RunResult(
        status=ExecutionStatus.FAILURE, tasks=[], global_errors=[PAYLOAD]
    )
    rendered = result._repr_html_()
    assert PAYLOAD not in rendered
    assert ESCAPED in rendered


def test_the_fields_that_were_already_escaped_still_are():
    """Regression guard on the two that were correct, so a refactor of the
    others cannot quietly lose them."""
    result = TaskResult(
        task_name=PAYLOAD, status=ExecutionStatus.FAILURE, error=PAYLOAD
    )
    rendered = result._repr_html_()
    assert PAYLOAD not in rendered
    assert rendered.count(ESCAPED) >= 2


def test_ordinary_output_is_unharmed():
    """Escaping must not mangle the normal case - the numbers and names still
    have to read correctly."""
    result = TaskResult(
        task_name="daily",
        status=ExecutionStatus.FAILURE,
        violations=[_violation(metric="column_mean", column="amount", value=7.5)],
    )
    rendered = result._repr_html_()
    for expected in ("daily", "column_mean", "amount", "7.5", "max"):
        assert expected in rendered, expected
