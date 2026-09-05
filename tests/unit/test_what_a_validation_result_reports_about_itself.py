"""How a `ValidationResult` reports its own outcome, cause and provenance.

`api.py` is the surface a library user touches: `validate()` returns one of
these, `build_metric_records` turns it into the records every output writer
renders, and `_metric_identity` decides which package each metric is
attributed to. Seven mutants survived here, and they divide into three
questions the result answers about itself.

**Which failure is reported when several occur.** Exit codes are ranked by
severity rather than by number, and several share a rank: `DATA_ERROR`,
`METRIC_ERROR` and `UNEXPECTED_ERROR` are all rank 3, `CONFIG_ERROR` and
`PLUGIN_ERROR` both rank 4. So `>` and `>=` are not interchangeable in
`promote_exit_code` -- the first choice keeps the first cause at a given
severity, the second lets any later failure of equal weight rewrite it. A run
that failed reading the data would start reporting a metric error, and the
person reading the code would look in the wrong place.

**When a failure is allowed to fail the run.** `record_action` promotes only
when the action failed, *and* was declared required, *and* carries an exit
code. All three clauses joined by `and`, and loosening any of them promotes on
a success or on an optional action -- a green run reported red because an
optional Slack notification worked.

**Which package a metric came from.** `plugin` in every metric record says
whether a metric is heldtospec's own or a third party's. The check is
`module == "heldtospec" or module.startswith("heldtospec.")`, and the dot is
load-bearing: this repository ships `heldtospec-ml` and `heldtospec-llm`,
whose modules begin `heldtospec_ml`. Without the dot they collapse into the
core package; with `!=` in place of `==`, every third-party plugin is
attributed to heldtospec. Provenance that is wrong is worse than absent,
because it is believed.

**Two survivors are left alive and argued**, because forcing them would mean
asserting things nobody depends on.

`module == "heldtospec" or module.startswith("heldtospec.")` reduces to the
second clause alone: `module == "heldtospec"` implies
`module.split(".", 1)[0] == "heldtospec"`, so the `if` branch and the `else`
branch return the same value for exactly the input the first clause matches.
Turning that `or` into an `and` changes nothing, checked over every shape --
bare, dotted, underscored, empty, and a module merely containing the word. The
`==` in the same expression is *not* equivalent and is tested above; the two
mutants sit on one line and only one of them is real.

The alternating row shade in the notebook table alternates either way; the
mutation swaps which of two near-identical yellows comes first. Pinning it
would assert a fact no reader can perceive and no consumer reads, which is
the failure `docs/TESTING_STRATEGY.md` calls forcing a number by killing
survivors that hold nothing. What is asserted instead is the property that
matters: adjacent rows differ and the pattern repeats.
"""

from __future__ import annotations

import re
from unittest.mock import Mock, patch

import polars as pl
import pytest

from heldtospec.api import ValidationResult, _metric_identity
from heldtospec.errors import ExitCode

FRAME = pl.DataFrame({"metric": ["row_count"], "value": [100.0]})


def _result(**kwargs) -> ValidationResult:
    return ValidationResult(results=FRAME, **kwargs)


class TestWhichFailureSurvivesPromotion:
    """Severity ranks, and what happens when two failures share one."""

    def test_a_more_severe_failure_replaces_a_lesser_one(self):
        result = _result(exit_code=ExitCode.THRESHOLD_VIOLATION)

        result.promote_exit_code(ExitCode.CONFIG_ERROR)

        assert result.exit_code == ExitCode.CONFIG_ERROR

    def test_a_less_severe_one_does_not(self):
        result = _result(exit_code=ExitCode.CONFIG_ERROR)

        result.promote_exit_code(ExitCode.THRESHOLD_VIOLATION)

        assert result.exit_code == ExitCode.CONFIG_ERROR

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            (ExitCode.DATA_ERROR, ExitCode.METRIC_ERROR),
            (ExitCode.METRIC_ERROR, ExitCode.UNEXPECTED_ERROR),
            (ExitCode.CONFIG_ERROR, ExitCode.PLUGIN_ERROR),
        ],
        ids=lambda code: code.name,
    )
    def test_an_equally_severe_one_leaves_the_first_cause_alone(self, first, second):
        """The comparison is strictly greater for this reason. A run that
        failed reading the data must not start reporting a metric error
        because something later failed just as badly -- the reported code is
        where the reader goes looking."""
        result = _result(exit_code=first)

        result.promote_exit_code(second)

        assert result.exit_code == first

    def test_the_ranks_this_relies_on_really_do_collide(self):
        """Non-vacuity, and a guard on the table itself: if every code had a
        distinct rank the rows above would be testing nothing."""
        from heldtospec.api import _exit_precedence

        assert _exit_precedence(int(ExitCode.DATA_ERROR)) == _exit_precedence(
            int(ExitCode.METRIC_ERROR)
        )
        assert _exit_precedence(int(ExitCode.CONFIG_ERROR)) == _exit_precedence(
            int(ExitCode.PLUGIN_ERROR)
        )
        assert ExitCode.DATA_ERROR != ExitCode.METRIC_ERROR

    def test_promotion_from_success_always_takes(self):
        result = _result(exit_code=ExitCode.SUCCESS)

        result.promote_exit_code(ExitCode.THRESHOLD_VIOLATION)

        assert result.exit_code == ExitCode.THRESHOLD_VIOLATION


class TestWhenAnActionIsAllowedToFailTheRun:
    """Three clauses, and each one alone is enough to withhold promotion."""

    @staticmethod
    def _after(status: str, required: bool, code: int | None) -> ExitCode:
        result = _result(exit_code=ExitCode.SUCCESS)
        result.record_action(
            name="slack", status=status, required=required, failure_exit_code=code
        )
        return ExitCode(result.exit_code)

    def test_a_required_action_that_failed_fails_the_run(self):
        assert self._after("failure", True, int(ExitCode.PLUGIN_ERROR)) == (
            ExitCode.PLUGIN_ERROR
        )

    def test_an_optional_action_that_failed_does_not(self):
        """`required: false` is the whole point of the flag."""
        assert self._after("failure", False, int(ExitCode.PLUGIN_ERROR)) == (
            ExitCode.SUCCESS
        )

    def test_a_required_action_that_succeeded_does_not(self):
        """Loosening the conjunction fails a green run because an optional
        notification worked."""
        assert self._after("success", True, int(ExitCode.PLUGIN_ERROR)) == (
            ExitCode.SUCCESS
        )

    def test_a_failure_with_no_code_to_promote_to_does_not(self):
        assert self._after("failure", True, None) == ExitCode.SUCCESS

    def test_the_action_is_recorded_either_way(self):
        """Withholding the promotion must not withhold the record: a reader
        still needs to see that the action ran and what it did."""
        result = _result(exit_code=ExitCode.SUCCESS)
        result.record_action(
            name="slack", status="failure", required=False, failure_exit_code=7
        )

        assert any(a["name"] == "slack" for a in result.action_outcomes)


class TestUnpackingAResult:
    """`results, exit_code, violations = result` is a documented shape."""

    def test_the_third_element_is_the_domain_objects(self):
        """The docstring's reason for `__iter__` existing: reach the violation
        objects "without creating a second runtime result". Yielding the
        dictionary form instead gives the caller a different type under the
        same name."""
        violations = [{"metric": "a", "column": "email"}]
        result = _result(exit_code=ExitCode.THRESHOLD_VIOLATION, violations=violations)

        _frame, code, unpacked = result

        assert code == ExitCode.THRESHOLD_VIOLATION
        assert unpacked == violations

    def test_it_yields_exactly_three_things(self):
        assert len(list(_result(exit_code=ExitCode.SUCCESS))) == 3

    def test_the_first_is_the_frame_and_the_second_an_exit_code(self):
        frame, code, _violations = _result(exit_code=ExitCode.SUCCESS)

        assert frame is FRAME
        assert isinstance(code, ExitCode)


class TestWhichPackageAMetricIsAttributedTo:
    """`plugin` is provenance, and wrong provenance is worse than none."""

    @staticmethod
    def _identity(module: str) -> dict:
        metadata = Mock()
        metadata.callable = Mock()
        metadata.callable.__module__ = module
        with patch("heldtospec.registry.get_metric_metadata", return_value=metadata):
            return _metric_identity("some_metric")

    @pytest.mark.parametrize(
        "module", ["heldtospec", "heldtospec.metrics.stats", "heldtospec.api"]
    )
    def test_a_core_module_is_attributed_to_heldtospec(self, module: str):
        assert self._identity(module)["plugin"] == "heldtospec"

    @pytest.mark.parametrize(
        ("module", "package"),
        [("acme.metrics", "acme"), ("acme", "acme"), ("vendor.pkg.mod", "vendor")],
    )
    def test_a_third_party_module_keeps_its_own_package(
        self, module: str, package: str
    ):
        """Replacing `==` with `!=` attributes every one of these to
        heldtospec, which is a provenance claim about somebody else's code."""
        assert self._identity(module)["plugin"] == package

    @pytest.mark.parametrize(
        "module", ["heldtospec_ml.metrics", "heldtospec_llm.judge"]
    )
    def test_this_projects_own_extensions_are_not_the_core_package(self, module: str):
        """The dot in `heldtospec.` is load-bearing and this repository ships
        the packages that prove it: `heldtospec-ml` and `heldtospec-llm` are
        separate distributions whose modules begin `heldtospec_`. Attributing
        them to the core hides which distribution a metric came from."""
        assert self._identity(module)["plugin"] != "heldtospec"

    def test_the_module_is_reported_alongside_the_package(self):
        identity = self._identity("acme.metrics.freshness")

        assert identity["module"] == "acme.metrics.freshness"
        assert identity["plugin"] == "acme"

    def test_a_metric_the_registry_does_not_know_is_attributed_to_the_pipeline(self):
        """Not to a third party, and not left blank: a record for a metric
        with no registration still has to say something a reader can act on."""
        identity = _metric_identity("no_such_metric_exists")

        assert identity["plugin"] == "heldtospec"
        assert identity["module"] == "heldtospec.pipeline"


class TestTheNotebookTable:
    """`_repr_html_` is what a notebook user sees, and it renders data."""

    @staticmethod
    def _html(violations: list[dict]) -> str:
        return _result(
            exit_code=ExitCode.THRESHOLD_VIOLATION, violations=violations
        )._repr_html_()

    def test_a_violation_names_its_column(self):
        html = self._html([{"metric": "a", "column": "email", "value": 1}])

        assert ">email<" in html

    def test_a_violation_with_no_column_shows_a_dash_instead(self):
        """Table-level metrics have no column, and an empty cell reads as a
        rendering fault rather than as "not applicable"."""
        html = self._html([{"metric": "a", "column": None, "value": 1}])

        assert "—" in html

    def test_the_dash_replaces_nothing_when_a_column_is_present(self):
        """Non-vacuity: swapping the fallback shows the dash for every row."""
        html = self._html([{"metric": "a", "column": "email", "value": 1}])

        assert "—" not in html

    def test_rows_alternate_shade(self):
        """Three violations, two shades, in a stable order. Reversing the
        parity is invisible for one row and obvious for three."""
        html = self._html(
            [
                {"metric": "a", "column": "x", "value": 1},
                {"metric": "b", "column": "y", "value": 2},
                {"metric": "c", "column": "z", "value": 3},
            ]
        )
        # Scoped to the two row shades: the surrounding chrome uses its own
        # colours, and matching every `background-color` picked those up.
        shades = re.findall(r"background-color: (#fff[0-9a-f]{3});", html)

        assert len(shades) == 3, shades
        assert shades[0] != shades[1], "adjacent rows must differ"
        assert shades[0] == shades[2], "and the pattern must repeat"
