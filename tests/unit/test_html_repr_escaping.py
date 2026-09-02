"""Jupyter HTML reprs must escape their content.

`TaskResult._repr_html_` and `ValidationResult._repr_html_` interpolated
task names, error text and violation fields straight into an HTML string.
Jupyter renders that output, so markup in any of those fields executes.

The violation `value` field is what makes this more than self-XSS: it carries
data-derived content, so a value inside an untrusted dataset could inject
markup into the notebook of whoever validates it.
"""

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.results import ExecutionStatus, RunResult, TaskResult

PAYLOAD = "<img src=x onerror=alert(1)>"
ESCAPED = "&lt;img"


def test_task_result_escapes_task_name():
    html = TaskResult(task_name=PAYLOAD, status=ExecutionStatus.SUCCESS)._repr_html_()
    assert PAYLOAD not in html
    assert ESCAPED in html


def test_task_result_escapes_error_text():
    html = TaskResult(
        task_name="t", status=ExecutionStatus.FAILURE, error=PAYLOAD
    )._repr_html_()
    assert PAYLOAD not in html


def test_validation_result_escapes_violation_fields():
    """`value` is data-derived - the field that makes this untrusted input."""
    result = ValidationResult(
        results=pl.DataFrame({"a": [1]}),
        # This said `passed=False`, which was silently discarded -- the result
        # rendered a green PASSED badge above its own violations. `passed` is
        # derived from the exit code now, so the failure has to be stated here.
        exit_code=ExitCode.THRESHOLD_VIOLATION,
        violations=[
            {
                "metric": PAYLOAD,
                "column": PAYLOAD,
                "value": PAYLOAD,
                "threshold_type": PAYLOAD,
                "threshold": PAYLOAD,
            }
        ],
    )
    html = result._repr_html_()
    assert PAYLOAD not in html
    assert ESCAPED in html


def test_ordinary_content_is_still_readable():
    """Escaping must not mangle normal output."""
    html = TaskResult(
        task_name="sales_quality", status=ExecutionStatus.SUCCESS
    )._repr_html_()
    assert "sales_quality" in html


@pytest.mark.parametrize(
    "payload",
    ['"><script>alert(1)</script>', "' onmouseover='alert(1)", "<b>bold</b>"],
)
def test_other_injection_shapes(payload):
    html = TaskResult(
        task_name="t", status=ExecutionStatus.FAILURE, error=payload
    )._repr_html_()
    assert payload not in html


def test_run_result_repr_html_does_not_raise():
    """The container repr must survive hostile task content."""
    run = RunResult(
        status=ExecutionStatus.FAILURE,
        tasks=[TaskResult(task_name=PAYLOAD, status=ExecutionStatus.FAILURE)],
    )
    assert isinstance(run._repr_html_(), str)
