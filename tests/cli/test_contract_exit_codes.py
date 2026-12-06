"""`heldtospec contract` must report what actually happened.

Two defects.

`handle_contract_command` ended every branch with
``return ExitCode.SUCCESS if result == 0 else ExitCode.CONFIG_ERROR``, throwing
away the code the callee had just worked out. `verify_contract` returns the
pipeline's own exit code, so a threshold breach (3), an unreadable file (2)
and a metric crash (4) were all reported as CONFIG_ERROR (1) - a CI job could
not tell "your contract file is broken" from "your data failed its checks"::

    pipeline=THRESHOLD_VIOLATION  verify_contract->3  handler->1  <-- COLLAPSED

And a contract that produced no checks returned SUCCESS, announcing that the
data matched a contract which had never been applied to it.
"""

import argparse
from importlib import import_module
from unittest.mock import MagicMock, patch

import pytest

from heldtospec.cli.contract import handle_contract_command, verify_contract
from heldtospec.contracts.mapper import (
    CheckDefinition,
    CompilationResult,
)

#: A check whose only job is to be non-empty, so `verify` proceeds to the
#: pipeline. Its content is irrelevant to exit-code propagation.
_ANY_CHECK = CheckDefinition(dataset="d", scope="table", metric="row_count")
from heldtospec.errors import ExitCode


@pytest.fixture
def verify_args(tmp_path):
    return argparse.Namespace(
        contract_command="verify",
        contract_path=tmp_path / "c.yaml",
        data_path=tmp_path / "d.csv",
    )


def _run_verify(pipeline_exit_code, checks=("check1",)):
    """Drive verify through the handler with a stubbed pipeline."""
    with (
        patch("heldtospec.cli.contract.load_contract") as mock_load,
        patch(
            "heldtospec.cli.contract.compile_contract",
            return_value=CompilationResult(checks=list(checks)),
        ),
        patch("heldtospec.cli.contract.checks_to_v1_config", return_value=MagicMock()),
        patch.object(
            import_module("heldtospec.cli.main"),
            "run_pipeline",
            return_value=(MagicMock(), pipeline_exit_code, []),
        ),
        patch("heldtospec.cli.contract.console"),
    ):
        mock_load.return_value = MagicMock()
        yield mock_load


class TestExitCodesSurviveTheHandler:
    @pytest.mark.parametrize(
        "code",
        [
            ExitCode.SUCCESS,
            ExitCode.DATA_ERROR,
            ExitCode.THRESHOLD_VIOLATION,
            ExitCode.METRIC_ERROR,
            ExitCode.PARTIAL_SUCCESS,
        ],
    )
    def test_verify_reports_the_pipeline_code(self, verify_args, code):
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[_ANY_CHECK]),
            ),
            patch(
                "heldtospec.cli.contract.checks_to_v1_config", return_value=MagicMock()
            ),
            patch.object(
                import_module("heldtospec.cli.main"),
                "run_pipeline",
                return_value=(MagicMock(), code, []),
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            mock_load.return_value = MagicMock()
            assert handle_contract_command(verify_args) == code

    def test_a_threshold_breach_is_not_a_config_error(self, verify_args):
        """The distinction CI depends on."""
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[_ANY_CHECK]),
            ),
            patch(
                "heldtospec.cli.contract.checks_to_v1_config", return_value=MagicMock()
            ),
            patch.object(
                import_module("heldtospec.cli.main"),
                "run_pipeline",
                return_value=(MagicMock(), ExitCode.THRESHOLD_VIOLATION, []),
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            mock_load.return_value = MagicMock()
            result = handle_contract_command(verify_args)
        assert result != ExitCode.CONFIG_ERROR
        assert result == ExitCode.THRESHOLD_VIOLATION

    def test_lint_reports_its_own_code(self, tmp_path):
        args = argparse.Namespace(contract_command="lint", path=tmp_path / "c.yaml")
        with (
            patch(
                "heldtospec.cli.contract.lint_contract",
                return_value=ExitCode.UNEXPECTED_ERROR,
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            assert handle_contract_command(args) == ExitCode.UNEXPECTED_ERROR

    def test_docs_reports_its_own_code(self, tmp_path):
        args = argparse.Namespace(
            contract_command="docs", contract_path=tmp_path / "c.yaml", output=None
        )
        with (
            patch(
                "heldtospec.cli.contract.generate_contract_docs",
                return_value=ExitCode.UNEXPECTED_ERROR,
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            assert handle_contract_command(args) == ExitCode.UNEXPECTED_ERROR

    def test_success_is_still_success(self, verify_args):
        """The risk of this change is turning passing runs into failures."""
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[_ANY_CHECK]),
            ),
            patch(
                "heldtospec.cli.contract.checks_to_v1_config", return_value=MagicMock()
            ),
            patch.object(
                import_module("heldtospec.cli.main"),
                "run_pipeline",
                return_value=(MagicMock(), ExitCode.SUCCESS, []),
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            mock_load.return_value = MagicMock()
            assert handle_contract_command(verify_args) == ExitCode.SUCCESS


class TestNothingCheckedIsNotSuccess:
    def test_a_contract_yielding_no_checks_fails(self, verify_args):
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[]),
            ),
            patch("heldtospec.cli.contract.console"),
        ):
            mock_load.return_value = MagicMock()
            result = verify_contract(verify_args.contract_path, verify_args.data_path)

        assert result != ExitCode.SUCCESS, (
            "reported the data matches a contract that was never applied to it"
        )
        assert result == ExitCode.CONFIG_ERROR

    def test_the_message_says_nothing_was_verified(self, verify_args):
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[]),
            ),
            patch("heldtospec.cli.contract.console") as mock_console,
        ):
            mock_load.return_value = MagicMock()
            verify_contract(verify_args.contract_path, verify_args.data_path)

        # console.print is handed rich Panels, whose repr hides the text.
        parts = []
        for call in mock_console.print.call_args_list:
            for arg in call.args:
                parts.append(str(getattr(arg, "renderable", arg)))
        printed = " ".join(parts).lower()

        assert "no checks" in printed, f"unclear message: {printed!r}"
        assert "verified" in printed

    def test_the_pipeline_is_never_run_with_no_checks(self, verify_args):
        with (
            patch("heldtospec.cli.contract.load_contract") as mock_load,
            patch(
                "heldtospec.cli.contract.compile_contract",
                return_value=CompilationResult(checks=[]),
            ),
            patch.object(
                import_module("heldtospec.cli.main"), "run_pipeline"
            ) as mock_run,
            patch("heldtospec.cli.contract.console"),
        ):
            mock_load.return_value = MagicMock()
            verify_contract(verify_args.contract_path, verify_args.data_path)
        mock_run.assert_not_called()
