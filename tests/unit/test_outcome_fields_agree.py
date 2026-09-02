"""The five ways a result states its outcome must not disagree.

The public envelope carries `passed`, `exit_code`, `status`,
`validation_exit_code` and `validation_status`. A consumer picks one. If they
can diverge, two dashboards reading the same file report different things -
which is finding 456 in a different costume: two places making the same
judgement, and the judgement not being the same.

Checked across the real outcomes rather than asserted from a table: clean,
threshold violation, partial degradation and sampled runs all produced mutually
consistent fields. This pins the relationships so they stay that way.
"""

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode

OUTCOMES = [
    ExitCode.SUCCESS,
    ExitCode.CONFIG_ERROR,
    ExitCode.DATA_ERROR,
    ExitCode.THRESHOLD_VIOLATION,
    ExitCode.METRIC_ERROR,
    ExitCode.UNEXPECTED_ERROR,
    ExitCode.PARTIAL_SUCCESS,
    ExitCode.PLUGIN_ERROR,
    ExitCode.TIMEOUT_ERROR,
    ExitCode.CANCELLED,
]


def _result(exit_code, validation_exit_code=None):
    # `validation_exit_code` is not a `from_pipeline` argument - it is assigned
    # afterwards, by the CLI, once a result action has had its chance to fail.
    # Constructing it the way production does keeps this test honest about the
    # order those two facts become known.
    result = ValidationResult.from_pipeline(
        pl.DataFrame({"metric": ["row_count"], "value": [3.0], "passed": [True]}),
        exit_code,
        [],
    )
    if validation_exit_code is not None:
        result.validation_exit_code = int(validation_exit_code)
    return result


def test_the_sweep_covers_every_exit_code():
    """A code added to the enum and not here would go unchecked."""
    assert {int(code) for code in OUTCOMES} == {int(code) for code in ExitCode}


@pytest.mark.parametrize("exit_code", OUTCOMES, ids=lambda c: c.name)
def test_passed_agrees_with_the_exit_code(exit_code):
    """`passed` is the field most consumers reach for first, and the only one
    that is a plain boolean - so it is the easiest to get silently wrong."""
    result = _result(exit_code)
    assert result.passed is (exit_code == ExitCode.SUCCESS)


@pytest.mark.parametrize("exit_code", OUTCOMES, ids=lambda c: c.name)
def test_the_serialized_envelope_matches_the_object(exit_code):
    envelope = _result(exit_code).to_dict()
    assert envelope["exit_code"] == int(exit_code)
    assert envelope["passed"] is (exit_code == ExitCode.SUCCESS)
    assert envelope["status"], "every outcome needs a name, not an empty string"


@pytest.mark.parametrize("exit_code", OUTCOMES, ids=lambda c: c.name)
def test_the_validation_code_defaults_to_the_run_code(exit_code):
    """`validation_exit_code` preserves the data-quality verdict when a *result
    action* later fails. With no such failure the two must agree, or a consumer
    reading the quality verdict gets a different answer for no reason."""
    result = _result(exit_code)
    assert result.validation_exit_code == int(exit_code)
    assert result.to_dict()["validation_status"] == result.to_dict()["status"]


def test_a_failing_action_does_not_rewrite_the_quality_verdict():
    """The case the field exists for: the data passed, and something after it
    broke. `status` may say the run failed; `validation_status` must still say
    the data was good, or the distinction is pointless."""
    result = _result(ExitCode.DATA_ERROR, validation_exit_code=ExitCode.SUCCESS)
    envelope = result.to_dict()

    assert envelope["exit_code"] == int(ExitCode.DATA_ERROR)
    assert envelope["validation_exit_code"] == int(ExitCode.SUCCESS)
    assert envelope["validation_status"] != envelope["status"]
