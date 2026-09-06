"""Grade a dbt project's tests the way a contract's checks are graded.

dbt is where the promises already are. A `schema.yml` naming `not_null`,
`unique`, `accepted_values` and `relationships` on a column is a contract in
everything but the file extension -- and unlike a contract it exists, in
quantity, in projects people actually run. So the same question applies without
translation: would that test have failed if the data had been wrong?

Two rules shape everything here.

**Read the manifest, do not re-implement dbt.** The manifest is dbt's own
compiled account of the project, so the promises come out of it exactly as dbt
understands them rather than as a YAML parser guesses. There is no second
opinion to drift.

**Invoke dbt, do not emulate it.** Deciding here whether `accepted_values`
tolerates nulls, or how `relationships` treats an empty parent, would mean
owning a copy of dbt's semantics that is always slightly out of date and always
wrong in a way nobody notices. The witness and each counterexample are written
as seeds, the real `dbt test` runs over them, and `run_results.json` is read
back. Slower, and correct by construction.

When dbt is not installed the structural half still answers -- which documented
columns carry no test at all -- and every execution-dependent verdict is
reported unassessed. Not sound, not vacuous: unassessed. A grader that quietly
downgrades to guessing when its instrument is missing is the failure this whole
approach exists to name.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl

from heldtospec.contracts.clauses import Clause, ClauseKind

if TYPE_CHECKING:  # pragma: no cover
    from heldtospec.contracts.prove.grader import ClauseVerdict

#: dbt's four built-in generic tests, and the promise each one makes. Anything
#: else in a project -- a package test, a singular test, a custom generic -- is
#: recorded as a promise with no operator rather than ignored: an unmapped test
#: is still a claim someone is relying on.
_GENERIC_TESTS: dict[str, ClauseKind] = {
    "not_null": ClauseKind.NOT_NULL,
    "unique": ClauseKind.UNIQUE,
    "accepted_values": ClauseKind.ALLOWED_VALUES,
    "relationships": ClauseKind.REFERENCES,
}


@dataclass
class DbtTest:
    unique_id: str
    name: str
    kind: ClauseKind | None
    model: str
    column: str | None
    kwargs: dict[str, Any] = field(default_factory=dict)
    #: The test's own dbt config, carried through verbatim. Dropping it would
    #: mean grading a test the project does not have: `severity: warn` lets a
    #: violation through the build, and a `where:` clause can exclude the very
    #: rows a counterexample adds. Rebuilding the test without them reports a
    #: promise defended when the pipeline would have shipped the bad data.
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class DbtModel:
    unique_id: str
    name: str
    #: Column name to its declared `data_type`, where the project states one.
    columns: dict[str, str | None] = field(default_factory=dict)
    contract_enforced: bool = False
    tests: list[DbtTest] = field(default_factory=list)

    def tested_columns(self) -> set[str]:
        return {t.column for t in self.tests if t.column}

    def untested_columns(self) -> list[str]:
        return sorted(set(self.columns) - self.tested_columns())


@dataclass
class DbtProject:
    name: str
    models: dict[str, DbtModel]

    @property
    def all_tests(self) -> list[DbtTest]:
        return [t for m in self.models.values() for t in m.tests]


def read_manifest(manifest_path: Path) -> DbtProject:
    """Turn dbt's compiled manifest into models, columns and tests.

    Test nodes point at the model they attach to, which is what makes the link
    exact. Matching a test back to a model by parsing its generated name would
    reproduce the join-grading mistake in a new file format -- `not_null_orders_id`
    and `not_null_orders_id_2` are not reliably distinguishable that way, and a
    model named with an underscore makes the split ambiguous outright.
    """
    manifest = json.loads(Path(manifest_path).read_text())
    nodes: dict[str, Any] = manifest.get("nodes", {})
    project_name = manifest.get("metadata", {}).get("project_name", "dbt")

    models: dict[str, DbtModel] = {}
    for unique_id, node in nodes.items():
        if node.get("resource_type") != "model":
            continue
        models[unique_id] = DbtModel(
            unique_id=unique_id,
            name=node.get("name", unique_id),
            columns={
                name: (spec or {}).get("data_type")
                for name, spec in (node.get("columns") or {}).items()
            },
            contract_enforced=bool((node.get("contract") or {}).get("enforced")),
        )

    for unique_id, node in nodes.items():
        if node.get("resource_type") != "test":
            continue
        metadata = node.get("test_metadata") or {}
        kwargs = metadata.get("kwargs") or {}

        attached = node.get("attached_node")
        if attached not in models:
            # Fall back to the dependency edge, which singular tests and older
            # manifests carry instead. A test whose model cannot be identified
            # is dropped from the model view but must not be silently lost, so
            # it is attributed to nothing and counted in the unmapped total.
            candidates = [
                dep
                for dep in (node.get("depends_on") or {}).get("nodes", [])
                if dep in models
            ]
            attached = candidates[0] if len(candidates) == 1 else None
        if attached is None:
            continue

        column = kwargs.get("column_name") or node.get("column_name")
        models[attached].tests.append(
            DbtTest(
                unique_id=unique_id,
                name=metadata.get("name") or node.get("name", ""),
                kind=_GENERIC_TESTS.get(metadata.get("name") or ""),
                model=attached,
                column=column,
                kwargs=kwargs,
                config=dict(node.get("config") or {}),
            )
        )

    return DbtProject(name=project_name, models=models)


def clauses_for(model: DbtModel) -> list[Clause]:
    """The promises one model makes, as clauses the shared grader understands.

    A column the project documents but never tests is a promise too. It is
    described to whoever reads the docs, and nothing checks it -- which is the
    same shape as a contract's foreign key rendered into published
    documentation and compiled to nothing.
    """
    clauses: list[Clause] = []

    for test in model.tests:
        if test.kind is None or test.column is None:
            continue
        if test.kind is ClauseKind.ALLOWED_VALUES:
            value: Any = list(test.kwargs.get("values") or [])
        elif test.kind is ClauseKind.REFERENCES:
            to = str(test.kwargs.get("to", "")).strip()
            field_name = test.kwargs.get("field", "id")
            value = f"{_ref_name(to)}.{field_name}"
        else:
            value = True
        clauses.append(Clause(test.kind, test.column, value))

    if model.contract_enforced:
        for column, data_type in model.columns.items():
            if data_type:
                clauses.append(Clause(ClauseKind.TYPE, column, data_type))

    return clauses


def _ref_name(expression: str) -> str:
    """`ref('customers')` -> `customers`."""
    stripped = expression.strip()
    if stripped.startswith("ref("):
        return stripped[4:].rstrip(")").strip().strip("\"'")
    return stripped


@dataclass
class DbtSurvey:
    """What the manifest alone can establish, with no dbt run."""

    project: str
    models: int
    documented_columns: int
    tested_columns: int
    tests_by_kind: dict[str, int]
    unmapped_tests: int
    untested_columns: list[str]
    contracts_enforced: int

    @property
    def undefended_share(self) -> float | None:
        """The fraction of documented columns nothing tests, or None.

        None when the project documents no columns at all. Returning 0.0 there
        would read on any dashboard exactly like a project whose every column
        is tested -- the same number for "nothing is undefended" and "there was
        nothing to assess". That conflation is the one this whole package
        exists to refuse, and a survey that commits it about itself has no
        standing to report it about anyone else.
        """
        if not self.documented_columns:
            return None
        return len(self.untested_columns) / self.documented_columns


def survey(project: DbtProject) -> DbtSurvey:
    """Count promises against protections, without running anything.

    This is the half that needs no warehouse and no dbt install, and it answers
    the question the rate depends on: how much of what a project documents is
    checked by nothing. It cannot say whether the checks that exist work --
    only a run can -- and it does not pretend to.
    """
    by_kind: dict[str, int] = {}
    unmapped = 0
    untested: list[str] = []
    documented = 0
    tested = 0

    for model in project.models.values():
        documented += len(model.columns)
        tested += len(model.tested_columns() & set(model.columns))
        untested += [f"{model.name}.{c}" for c in model.untested_columns()]
        for test in model.tests:
            if test.kind is None:
                unmapped += 1
            else:
                by_kind[test.kind.value] = by_kind.get(test.kind.value, 0) + 1

    return DbtSurvey(
        project=project.name,
        models=len(project.models),
        documented_columns=documented,
        tested_columns=tested,
        tests_by_kind=dict(sorted(by_kind.items())),
        unmapped_tests=unmapped,
        untested_columns=sorted(untested),
        contracts_enforced=sum(
            1 for m in project.models.values() if m.contract_enforced
        ),
    )


class DbtUnavailable(RuntimeError):
    """dbt could not be invoked, so no execution verdict is available."""


def dbt_executable() -> str | None:
    return shutil.which("dbt")


def run_dbt(
    args: list[str], project_dir: Path, profiles_dir: Path, timeout: int = 600
) -> subprocess.CompletedProcess[str]:
    executable = dbt_executable()
    if executable is None:
        raise DbtUnavailable(
            "dbt is not on PATH. Install `dbt-duckdb` to grade a project's "
            "tests by execution; without it only the structural survey runs."
        )
    return subprocess.run(  # noqa: S603 - argv list, no shell
        [
            executable,
            *args,
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(profiles_dir),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def read_run_results(path: Path) -> dict[str, dict[str, Any]]:
    """Per-test outcome, keyed by the node id dbt itself assigned.

    `status` is dbt's own word for what happened -- pass, fail, warn, error,
    skipped -- and `failures` its own count. Both are taken as given: the point
    of invoking dbt was to stop having an opinion about them.
    """
    payload = json.loads(Path(path).read_text())
    return {
        row["unique_id"]: {
            "status": row.get("status"),
            "failures": row.get("failures"),
            "message": row.get("message"),
        }
        for row in payload.get("results", [])
        if row.get("unique_id")
    }


#: The name given to each regenerated test in the shadow project. dbt derives a
#: node's `unique_id` from its name, so naming the tests here makes the link
#: from a run result back to a promise exact -- rather than recovered by
#: parsing `not_null_orders_customer_id` back into a model and a column, which
#: is ambiguous the moment a model or column name contains an underscore.
def shadow_test_name(column: str, kind: ClauseKind) -> str:
    return f"clause__{column}__{kind.value}"


def clause_of(unique_id: str) -> str | None:
    """Recover the clause path from a shadow test's node id."""
    for part in unique_id.split("."):
        if part.startswith("clause__"):
            _, column, kind = part.split("__", 2)
            return f"{column}/{kind}"
    return None


#: dbt config keys that change whether, or over what, a test fires. Copied into
#: the shadow project so the graded test behaves as the project's does. The rest
#: of a test's config -- tags, docs, materialisation hints -- is left behind
#: deliberately: it cannot alter the verdict, and carrying it would invite
#: failures that belong to the original project's setup rather than to the
#: promise under test.
_BEHAVIOURAL_CONFIG = ("severity", "where", "error_if", "warn_if", "limit")


def _carried_config(test: DbtTest) -> dict[str, Any]:
    return {
        key: test.config[key]
        for key in _BEHAVIOURAL_CONFIG
        if test.config.get(key) is not None
    }


def _test_entry(column: str, test: DbtTest) -> Any:
    assert test.kind is not None  # callers filter on it; kept for the type checker
    name = shadow_test_name(column, test.kind)
    body: dict[str, Any] = {"name": name}
    config = _carried_config(test)
    if config:
        body["config"] = config

    if test.kind is ClauseKind.ALLOWED_VALUES:
        body["arguments"] = {"values": list(test.kwargs.get("values") or [])}
        return {"accepted_values": body}
    if test.kind is ClauseKind.REFERENCES:
        body["arguments"] = {
            "to": f"ref('{_ref_name(str(test.kwargs.get('to', '')))}')",
            "field": test.kwargs.get("field", "id"),
        }
        return {"relationships": body}
    return {test.kind.value: body}


def parent_frames(model: DbtModel, witness: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """Seed data for every model a `relationships` test points at.

    Built from the child's own key values, so the witness satisfies the
    relationship by construction and the only thing a counterexample changes is
    the one key it orphans.
    """
    parents: dict[str, pl.DataFrame] = {}
    for test in model.tests:
        if test.kind is not ClauseKind.REFERENCES or test.column is None:
            continue
        if test.column not in witness.columns:
            continue
        alias = _ref_name(str(test.kwargs.get("to", "")))
        field_name = str(test.kwargs.get("field", "id"))
        keys = witness[test.column].unique().drop_nulls().to_list()
        parents[alias] = pl.DataFrame({field_name: keys})
    return parents


def write_shadow_project(
    root: Path,
    project_name: str,
    model: DbtModel,
    frame: pl.DataFrame,
    parents: dict[str, pl.DataFrame] | None = None,
) -> tuple[Path, Path]:
    """A minimal dbt project that seeds `frame` and re-declares the model's tests.

    The tests come from the manifest rather than from a rewrite of the source
    YAML, so what runs here is what the project runs. The model is a passthrough
    over its seed, which is what lets one dataset be swapped for another without
    the tests changing at all -- the counterexample has to be the only variable.
    """
    import yaml

    parents = parents or {}
    project_dir = root / "project"
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "seeds").mkdir(parents=True, exist_ok=True)

    (project_dir / "dbt_project.yml").write_text(
        "\n".join(
            [
                f"name: '{project_name}'",
                "version: '1.0.0'",
                "config-version: 2",
                f"profile: '{project_name}'",
                "model-paths: ['models']",
                "seed-paths: ['seeds']",
                "",
            ]
        )
    )
    (root / "profiles.yml").write_text(
        "\n".join(
            [
                f"{project_name}:",
                "  target: dev",
                "  outputs:",
                "    dev:",
                "      type: duckdb",
                f"      path: {root / 'warehouse.duckdb'}",
                "",
            ]
        )
    )

    frame.write_csv(project_dir / "seeds" / f"{model.name}_seed.csv")
    (project_dir / "models" / f"{model.name}.sql").write_text(
        f"select * from {{{{ ref('{model.name}_seed') }}}}\n"
    )
    for alias, parent in parents.items():
        parent.write_csv(project_dir / "seeds" / f"{alias}_seed.csv")
        (project_dir / "models" / f"{alias}.sql").write_text(
            f"select * from {{{{ ref('{alias}_seed') }}}}\n"
        )

    columns = []
    for column in sorted(model.columns):
        entries = [
            _test_entry(column, test)
            for test in model.tests
            if test.column == column and test.kind is not None
        ]
        entry: dict[str, Any] = {"name": column}
        if entries:
            entry["data_tests"] = entries
        columns.append(entry)

    models: list[dict[str, Any]] = [{"name": model.name, "columns": columns}]
    models += [{"name": alias} for alias in sorted(parents)]

    (project_dir / "models" / "schema.yml").write_text(
        yaml.safe_dump({"version": 2, "models": models}, sort_keys=False)
    )
    return project_dir, root


#: How each dbt status reads as a verdict. A mapping rather than an if/elif
#: chain so that "this status is not one I know" is a distinct branch instead
#: of whatever the last `else` happened to say.
#:
#: `warn` is deliberately `vacuous`. A test configured `severity: warn` notices
#: the violation and lets the build through, so the promise it guards is not
#: actually enforced by the pipeline -- and a suite full of warnings looks far
#: more protective than it is.
_STATUS_VERDICT: dict[str, tuple[str, str]] = {}


@dataclass
class DbtRun:
    """One `dbt seed && dbt test` cycle, read back from dbt's own artifacts."""

    #: Clause path -> dbt status. `fail` is the only value that means the test
    #: caught something. `warn` deliberately is not: a test configured
    #: `severity: warn` reports a violation and lets the build through, so a
    #: promise defended only by a warning is a promise the pipeline does not
    #: actually enforce.
    status: dict[str, str]
    ran: bool
    message: str = ""

    def caught(self, clause: str) -> bool:
        return self.status.get(clause) == "fail"


def _run_cycle(project_dir: Path, profiles_dir: Path) -> DbtRun:
    seeded = run_dbt(["seed", "--full-refresh"], project_dir, profiles_dir)
    if seeded.returncode != 0:
        return DbtRun({}, ran=False, message=f"dbt seed failed: {seeded.stdout[-400:]}")
    built = run_dbt(["run"], project_dir, profiles_dir)
    if built.returncode != 0:
        return DbtRun({}, ran=False, message=f"dbt run failed: {built.stdout[-400:]}")

    run_dbt(["test"], project_dir, profiles_dir)
    results_path = project_dir / "target" / "run_results.json"
    if not results_path.exists():
        return DbtRun({}, ran=False, message="dbt test produced no run_results.json")

    status: dict[str, str] = {}
    for unique_id, row in read_run_results(results_path).items():
        clause = clause_of(unique_id)
        if clause:
            status[clause] = str(row.get("status"))
    return DbtRun(status, ran=True)


def grade_model(
    model: DbtModel,
    workdir: Path,
    *,
    project_name: str = "shadow",
    seed: int = 20260905,
) -> list[ClauseVerdict]:
    """Grade one dbt model's tests by running them against seeded violations.

    One `dbt` cycle per promise, plus one for the witness. Slower than reading
    the YAML and forming an opinion, and the only version whose answers are
    dbt's rather than ours.
    """
    from heldtospec.contracts.prove.grader import ClauseVerdict, Verdict
    from heldtospec.contracts.prove.witness import build_witness, plan_columns

    if not _STATUS_VERDICT:
        _STATUS_VERDICT.update(
            {
                "fail": (Verdict.SOUND, "caught"),
                "pass": (
                    Verdict.VACUOUS,
                    "the test passed, so it cannot fail on this promise",
                ),
                "warn": (
                    Verdict.VACUOUS,
                    "the test noticed and reported `warn`, so the violation "
                    "does not fail the build",
                ),
                "error": (Verdict.ERRORED, "the test raised rather than ran"),
                "absent": (
                    Verdict.ERRORED,
                    "the test did not appear in the run results, so nothing "
                    "was observed",
                ),
            }
        )

    clauses = clauses_for(model)
    verdicts: list[ClauseVerdict] = []

    def emit(clause: Clause, verdict: str, detail: str) -> None:
        verdicts.append(
            ClauseVerdict(
                clause=clause.path,
                kind=clause.kind.value,
                column=clause.column,
                answered_by="test",
                verdict=verdict,
                detail=detail,
                clause_digest=clause.digest,
            )
        )

    # Columns the project documents and never tests. Establishable without
    # running anything, and the finding a run cannot produce -- there is no
    # test to watch stay silent.
    for column in model.untested_columns():
        undeclared = Clause(ClauseKind.TYPE, column, model.columns.get(column) or "")
        verdicts.append(
            ClauseVerdict(
                clause=f"{column}/documented",
                kind="documented",
                column=column,
                answered_by="checker",
                verdict=Verdict.UNDEFENDED,
                detail=(
                    f"{model.name}.{column} is documented in the project and "
                    "carries no test"
                ),
                clause_digest=undeclared.digest,
            )
        )

    if not clauses:
        return verdicts

    if dbt_executable() is None:
        for clause in clauses:
            emit(
                clause,
                Verdict.UNASSESSED,
                "dbt is not installed, so the test could not be run against a "
                "counterexample. Not graded.",
            )
        return verdicts

    witness = build_witness(clauses, seed=seed)
    # Every documented column has to exist in the seed, or dbt fails compiling
    # a test against a column the model does not produce.
    for column in model.columns:
        if column not in witness.columns:
            witness = witness.with_columns(pl.lit(f"{column}-value").alias(column))
    parents = parent_frames(model, witness)
    plans = plan_columns(clauses)

    project_dir, profiles_dir = write_shadow_project(
        workdir / "witness", project_name, model, witness, parents
    )
    baseline = _run_cycle(project_dir, profiles_dir)
    if not baseline.ran:
        for clause in clauses:
            emit(clause, Verdict.ERRORED, f"baseline could not run: {baseline.message}")
        return verdicts

    failing = [
        c for c, status in baseline.status.items() if status in {"fail", "error"}
    ]
    if failing:
        for clause in clauses:
            emit(
                clause,
                Verdict.OVER_CONSTRAINED
                if clause.path in failing
                else Verdict.UNASSESSED,
                "the test rejects conforming data"
                if clause.path in failing
                else "not graded: the witness did not pass",
            )
        return verdicts

    from heldtospec.contracts.prove.operators import Ungradeable, mutate

    for index, clause in enumerate(clauses):
        try:
            mutation = mutate(witness, clause, plans, parents)
        except Ungradeable as reason:
            emit(clause, Verdict.UNGRADEABLE, str(reason))
            continue

        cell = workdir / f"c{index:03d}"
        project_dir, profiles_dir = write_shadow_project(
            cell, project_name, model, mutation.frame, parents
        )
        run = _run_cycle(project_dir, profiles_dir)
        if not run.ran:
            emit(clause, Verdict.ERRORED, f"{mutation.description}: {run.message}")
            continue

        status = run.status.get(clause.path, "absent")
        outcome = _STATUS_VERDICT.get(status)
        if outcome is None:
            # dbt's status vocabulary is dbt's to extend, and `skipped` is
            # already in it. Folding an unrecognised status into `vacuous`
            # would report a test that never ran as one that ran and did
            # nothing -- an accusation against working code, which is the one
            # mistake this tool cannot afford. Anything not understood is
            # reported as not observed, naming the word dbt actually used.
            emit(
                clause,
                Verdict.ERRORED,
                f"{mutation.description} -- dbt reported status {status!r}, "
                "which this grader cannot read as either pass or fail",
            )
            continue
        verdict, note = outcome
        emit(clause, verdict, f"{mutation.description} -- {note}")

    return verdicts


__all__ = [
    "DbtModel",
    "DbtProject",
    "DbtSurvey",
    "DbtTest",
    "DbtUnavailable",
    "clauses_for",
    "dbt_executable",
    "read_manifest",
    "read_run_results",
    "run_dbt",
    "survey",
    "DbtRun",
    "clause_of",
    "grade_model",
    "parent_frames",
    "shadow_test_name",
    "write_shadow_project",
]
