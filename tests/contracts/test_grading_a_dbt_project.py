"""Reading a dbt project's promises, and grading its tests by running them.

dbt is where declarative data promises already exist in quantity, so it is both
the adapter that makes this tool adoptable -- point it at the project you have,
rather than migrating to a new contract format -- and the only route to a large
enough sample to measure how often a test cannot fail.

The structural half needs no dbt. The execution half needs a real one, and
skips loudly rather than passing quietly when dbt is missing: a suite that goes
green because the instrument was absent is the failure this whole approach
exists to name.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from heldtospec.contracts.clauses import ClauseKind
from heldtospec.contracts.prove import Verdict
from heldtospec.contracts.prove.dbt import (
    clause_of,
    clauses_for,
    grade_model,
    read_manifest,
    shadow_test_name,
    survey,
)

dbt_required = pytest.mark.skipif(
    shutil.which("dbt") is None,
    reason="dbt is not installed; the execution half cannot be exercised",
)

SCHEMA = """
version: 2
models:
  - name: customers
    columns:
      - name: id
        data_tests: [unique, not_null]
  - name: orders
    columns:
      - name: order_id
        data_tests: [not_null, unique]
      - name: status
        data_tests:
          - accepted_values:
              config:
                severity: warn
              arguments:
                values: ['open', 'closed']
      - name: amount
        description: "documented, tested by nothing"
      - name: customer_id
        data_tests:
          - relationships:
              arguments:
                to: ref('customers')
                field: id
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Path:
    """A dbt project with one promise of each shape, parsed by dbt itself.

    Parsed rather than hand-written as JSON: the manifest is dbt's account of
    the project, and a fixture that forged one would test this adapter against
    a format only the test believes in.
    """
    if shutil.which("dbt") is None:
        pytest.skip("dbt is not installed")

    root = tmp_path_factory.mktemp("dbtproj")
    proj = root / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "seeds").mkdir(parents=True)

    (proj / "dbt_project.yml").write_text(
        "name: 'demo'\nversion: '1.0.0'\nconfig-version: 2\nprofile: 'demo'\n"
        "model-paths: ['models']\nseed-paths: ['seeds']\n"
    )
    (root / "profiles.yml").write_text(
        "demo:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n"
        f"      path: {root / 'wh.duckdb'}\n"
    )
    (proj / "seeds" / "orders_seed.csv").write_text(
        "order_id,status,amount,customer_id\n1,open,10,1\n2,closed,20,2\n3,open,30,3\n"
    )
    (proj / "seeds" / "customers_seed.csv").write_text("id\n1\n2\n3\n")
    (proj / "models" / "orders.sql").write_text(
        "select * from {{ ref('orders_seed') }}\n"
    )
    (proj / "models" / "customers.sql").write_text(
        "select * from {{ ref('customers_seed') }}\n"
    )
    (proj / "models" / "schema.yml").write_text(SCHEMA)

    subprocess.run(  # noqa: S603
        [
            shutil.which("dbt"),
            "parse",
            "--project-dir",
            str(proj),
            "--profiles-dir",
            str(root),
        ],
        capture_output=True,
        check=True,
        timeout=300,
    )
    return proj / "target" / "manifest.json"


@pytest.fixture(scope="module")
def orders(project):
    parsed = read_manifest(project)
    return next(m for m in parsed.models.values() if m.name == "orders")


class TestReadingWhatTheProjectPromises:
    def test_all_four_generic_tests_are_recognised(self, project):
        result = survey(read_manifest(project))

        assert result.tests_by_kind == {
            "allowed_values": 1,
            "not_null": 2,
            "references": 1,
            "unique": 2,
        }
        assert result.unmapped_tests == 0

    def test_a_documented_untested_column_is_a_promise_nothing_keeps(self, project):
        """The same shape as a contract's foreign key rendered into published
        docs and compiled to nothing: described to whoever reads it, checked by
        nobody."""
        result = survey(read_manifest(project))

        assert result.untested_columns == ["orders.amount"]

    def test_a_relationship_names_the_model_it_points_at(self, orders):
        clauses = clauses_for(orders)
        fk = next(c for c in clauses if c.kind is ClauseKind.REFERENCES)

        assert fk.value == "customers.id"

    def test_the_tests_config_is_carried_not_dropped(self, orders):
        """`severity: warn` decides whether a violation stops the build. A
        shadow project that rebuilt the test without it would grade a test the
        project does not have, and report a promise defended when the pipeline
        would have shipped the bad data."""
        by_name = {t.name: t.config.get("severity") for t in orders.tests}

        assert str(by_name["accepted_values"]).lower() == "warn"

    def test_a_test_is_linked_to_its_model_by_the_manifest_not_its_name(self, project):
        """`not_null_orders_order_id` cannot be split back into model and column
        reliably -- an underscore in either name makes it ambiguous. The
        manifest states the attachment, so it is read rather than parsed."""
        parsed = read_manifest(project)
        raw = json.loads(project.read_text())
        declared = sum(
            1 for n in raw["nodes"].values() if n.get("resource_type") == "test"
        )

        assert len(parsed.all_tests) == declared


class TestTheShadowProjectRoundTrips:
    def test_a_clause_survives_the_trip_through_a_node_id(self):
        name = shadow_test_name("customer_id", ClauseKind.REFERENCES)

        assert clause_of(f"test.demo.{name}.abc123") == "customer_id/references"

    def test_an_unrelated_node_id_yields_nothing(self):
        """Returning a plausible-looking clause for a node that is not ours
        would attribute someone else's test result to one of our promises."""
        assert clause_of("test.demo.not_null_orders_order_id.9f2") is None


@dbt_required
class TestGradingByExecution:
    @staticmethod
    @pytest.fixture(scope="class")
    def verdicts(orders, tmp_path_factory):
        graded = grade_model(
            orders, tmp_path_factory.mktemp("grade"), project_name="demo"
        )
        return {v.clause: v for v in graded}

    @pytest.mark.parametrize(
        "clause",
        ["order_id/not_null", "order_id/unique", "customer_id/references"],
    )
    def test_a_working_test_catches_its_violation(self, verdicts, clause):
        assert verdicts[clause].verdict == Verdict.SOUND

    def test_a_warn_severity_test_cannot_fail_the_build(self, verdicts):
        """It notices, reports `warn`, and lets the pipeline through. A test
        that cannot stop bad data is decoration with a log line, and it is the
        commonest way a dbt suite looks more protective than it is."""
        verdict = verdicts["status/allowed_values"]

        assert verdict.verdict == Verdict.VACUOUS
        assert "warn" in verdict.detail

    def test_the_untested_column_is_undefended(self, verdicts):
        assert verdicts["amount/documented"].verdict == Verdict.UNDEFENDED

    def test_nothing_is_reported_sound_without_having_been_run(self, verdicts):
        """Every `sound` here means a real `dbt test` returned `fail` on a real
        counterexample. Nothing is inferred from the YAML."""
        for verdict in verdicts.values():
            if verdict.verdict == Verdict.SOUND:
                assert "caught" in verdict.detail


class TestWithoutDbtNothingIsAssumed:
    def test_execution_verdicts_are_unassessed_not_sound(
        self, orders, tmp_path, monkeypatch
    ):
        """A grader that quietly downgrades to guessing when its instrument is
        missing produces exactly the false confidence it was built to remove."""
        monkeypatch.setattr(
            "heldtospec.contracts.prove.dbt.dbt_executable", lambda: None
        )

        graded = {v.clause: v.verdict for v in grade_model(orders, tmp_path)}

        assert graded["order_id/not_null"] == Verdict.UNASSESSED
        assert Verdict.SOUND not in graded.values()
        # The structural finding does not need dbt and is still reported.
        assert graded["amount/documented"] == Verdict.UNDEFENDED


class TestTheSurveyDoesNotFlatterAnEmptyProject:
    """A number that means two things means neither.

    `undefended_share` divides untested columns by documented ones. With no
    documented columns there is nothing to divide, and the obvious answer --
    zero -- reads on any report exactly like a project whose every column is
    tested. Green for "fully covered" and green for "nothing was looked at" is
    the conflation this package exists to refuse; committing it about our own
    survey would leave no standing to report it about anyone else.
    """

    @staticmethod
    def project_with(models):
        from heldtospec.contracts.prove.dbt import DbtProject

        return DbtProject(name="p", models=models)

    def test_a_project_with_nothing_documented_reports_no_basis(self):
        from heldtospec.contracts.prove.dbt import survey

        assert survey(self.project_with({})).undefended_share is None

    def test_a_fully_tested_project_reports_zero(self):
        """The other side of the distinction: zero has to stay available and
        has to mean something."""
        from heldtospec.contracts.prove.dbt import DbtModel, DbtTest, survey

        model = DbtModel(unique_id="m.p.o", name="orders", columns={"id": "int"})
        model.tests.append(
            DbtTest(
                unique_id="t.p.x",
                name="not_null",
                kind=ClauseKind.NOT_NULL,
                model="m.p.o",
                column="id",
            )
        )

        assert survey(self.project_with({"m.p.o": model})).undefended_share == 0.0

    def test_a_half_tested_project_reports_the_fraction(self):
        from heldtospec.contracts.prove.dbt import DbtModel, DbtTest, survey

        model = DbtModel(
            unique_id="m.p.o", name="orders", columns={"id": "int", "amount": "float"}
        )
        model.tests.append(
            DbtTest(
                unique_id="t.p.x",
                name="not_null",
                kind=ClauseKind.NOT_NULL,
                model="m.p.o",
                column="id",
            )
        )

        assert survey(self.project_with({"m.p.o": model})).undefended_share == 0.5


class TestReadingDbtsOwnResults:
    """`run_results.json` is dbt's account of what happened; we only read it."""

    def test_each_test_outcome_is_keyed_by_the_node_id_dbt_assigned(self, tmp_path):
        from heldtospec.contracts.prove.dbt import read_run_results

        path = tmp_path / "run_results.json"
        path.write_text(
            '{"results": ['
            '{"unique_id": "test.p.a", "status": "fail", "failures": 3},'
            '{"unique_id": "test.p.b", "status": "pass", "failures": 0}]}'
        )

        results = read_run_results(path)

        assert results["test.p.a"]["status"] == "fail"
        assert results["test.p.a"]["failures"] == 3

    def test_a_row_with_no_node_id_is_dropped_rather_than_keyed_on_none(self, tmp_path):
        """Keying it on None would let one malformed row shadow another, and
        the grader would read a status belonging to nothing."""
        from heldtospec.contracts.prove.dbt import read_run_results

        path = tmp_path / "run_results.json"
        path.write_text('{"results": [{"status": "fail"}, {"unique_id": "t.a"}]}')

        assert list(read_run_results(path)) == ["t.a"]

    def test_a_run_with_no_results_reads_as_empty_not_as_an_error(self, tmp_path):
        """An empty result set is what a run that compiled nothing produces.
        The grader treats a clause absent from the results as `errored`, which
        is the correct reading -- so this must not raise on the way there."""
        from heldtospec.contracts.prove.dbt import read_run_results

        path = tmp_path / "run_results.json"
        path.write_text('{"metadata": {}}')

        assert read_run_results(path) == {}
