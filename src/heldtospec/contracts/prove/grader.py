"""Run the witness and every counterexample, and say what the check set is worth.

The classification rests on one link and it has to be exact. `checks_to_v1_config`
names task *i* `contract_check_{i}` from the *i*-th compiled check, and each
compiled check carries the clause paths it discharges -- so a task outcome maps
back to a promise by index, never by matching a column and a metric name. That
matters here more than anywhere: two different clauses compile to
`column_null_percentage` on the same column (a `not_null` on the column, and a
table-wide null share that visits every column), so a name-matched attribution
would credit one clause with the other's protection and report a vacuous check
sound.

The baseline is checked before anything is graded. A verdict read against a
witness that already fails is a verdict about the generator, and reporting a
contract over-constrained on the strength of a generator bug is worse than
reporting nothing.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from heldtospec.contracts.clauses import Clause, ClauseKind, enumerate_clauses
from heldtospec.contracts.mapper import (
    CheckDefinition,
    CompilationResult,
    checks_to_v1_config,
    compile_contract,
)
from heldtospec.contracts.models import ContractDefinition
from heldtospec.contracts.prove.operators import Ungradeable, mutate
from heldtospec.contracts.prove.witness import (
    ColumnPlan,
    WitnessUnsatisfiable,
    build_witness,
    plan_columns,
)

logger = logging.getLogger(__name__)


class Verdict:
    """The six verdicts, plus the states that are honestly not verdicts."""

    SOUND = "sound"
    VACUOUS = "vacuous"
    OVER_CONSTRAINED = "over_constrained"
    INVERTED = "inverted"
    UNDEFENDED = "undefended"
    MISATTRIBUTED = "misattributed"
    #: Not verdicts. Counted apart from `sound` in every report, because the
    #: difference between "this promise is kept" and "nobody looked" is the
    #: whole reason for grading in the first place.
    ACCEPTED = "accepted"
    UNGRADEABLE = "ungradeable"
    ERRORED = "errored"
    UNASSESSED = "unassessed"


#: Verdicts that mean a real defect someone should act on. `ungradeable` and
#: `accepted` are deliberately absent: one is a limit of the tool and the other
#: is a decision already taken, and counting either as a finding would inflate
#: the number that decides whether this is worth anyone's morning.
ACTIONABLE = frozenset(
    {
        Verdict.VACUOUS,
        Verdict.OVER_CONSTRAINED,
        Verdict.INVERTED,
        Verdict.UNDEFENDED,
        Verdict.MISATTRIBUTED,
    }
)

#: SLA promises can only be broken by the passage of time or the absence of
#: data, so in production they fire after the fact rather than at a gate.
_RUNTIME_KINDS = frozenset(
    {ClauseKind.FRESHNESS, ClauseKind.MIN_ROWS, ClauseKind.MAX_NULL_PERCENTAGE}
)


@dataclass
class ClauseVerdict:
    clause: str
    kind: str
    column: str | None
    answered_by: str
    verdict: str
    detail: str
    clause_digest: str
    fired: list[str] = field(default_factory=list)


@dataclass
class ProofResult:
    contract: str
    version: str
    verdicts: list[ClauseVerdict]
    witness_digest: str | None = None
    baseline_failed: bool = False

    @property
    def actionable(self) -> list[ClauseVerdict]:
        return [v for v in self.verdicts if v.verdict in ACTIONABLE]

    def count(self, verdict: str) -> int:
        return sum(1 for v in self.verdicts if v.verdict == verdict)


def _answered_by(clause: Clause) -> str:
    if clause.accepted:
        return "accepted"
    if clause.kind in _RUNTIME_KINDS:
        return "runtime"
    return "checker"


@dataclass
class _Run:
    """One execution of the full check set over one dataset."""

    fired: set[int]
    errored: set[int]
    exit_code: int
    #: Checks that reported no outcome at all. The pipeline stops scheduling
    #: tasks once one raises, so a check later in the list simply never runs --
    #: and its absence from the results is indistinguishable, at a glance, from
    #: having run and stayed quiet. Reading that silence as "did not fire" would
    #: report the check vacuous when in fact nobody looked.
    absent: set[int] = field(default_factory=set)

    @property
    def clean(self) -> bool:
        return not self.fired and not self.errored and not self.absent


class _Executor:
    """Runs the check set, writing every dataset to a path of its own.

    The unique path is not hygiene. `SchemaCache` is enabled by default and
    keyed by path, so reusing one filename across runs serves a cached layout
    for a file whose schema has since changed -- which surfaces as parquet
    reader errors attributed to whichever check happened to touch the column
    first. Read without knowing the cause, those errors look exactly like the
    checker defects this tool exists to find.
    """

    def __init__(self, checks: list[CheckDefinition], workdir: Path) -> None:
        self.checks = checks
        self.workdir = workdir
        self.workdir.mkdir(parents=True, exist_ok=True)
        self._n = 0

    def run(self, frame: pl.DataFrame, label: str) -> _Run:
        from heldtospec.cli.runner import run_pipeline

        self._n += 1
        # Clause paths read like `<table>/min_rows`, and Windows refuses `<`,
        # `>` and several other characters in a file name. The counter keeps
        # names unique, so the label only has to be readable.
        safe = re.sub(r"[^\w.-]", "_", label)
        path = self.workdir / f"{self._n:04d}_{safe}.parquet"
        frame.write_parquet(path)
        result = run_pipeline(checks_to_v1_config(self.checks, path))

        fired: set[int] = set()
        errored: set[int] = set()
        seen: set[int] = set()
        for outcome in getattr(result, "task_outcomes", []) or []:
            index = _task_index(outcome.get("name"))
            if index is None:
                continue
            if outcome.get("violation_count"):
                fired.add(index)
            elif outcome.get("status") not in {"success", None}:
                # A task that neither passed nor produced a violation did not
                # look. Folding this into `fired` would report a crashed check
                # as a working one; folding it into silence would report it
                # sound.
                errored.add(index)
            seen.add(index)
        return _Run(
            fired=fired,
            errored=errored,
            exit_code=int(result.exit_code),
            absent=set(range(len(self.checks))) - seen,
        )


def _task_index(name: object) -> int | None:
    if not isinstance(name, str) or not name.startswith("contract_check_"):
        return None
    try:
        return int(name.rsplit("_", 1)[1])
    except (IndexError, ValueError):
        return None


def _digest_frame(frame: pl.DataFrame) -> str:
    import hashlib

    return (
        "sha256:" + hashlib.sha256(frame.write_csv().encode("utf-8")).hexdigest()[:16]
    )


def _grade_a_failing_baseline(
    clauses: list[Clause],
    clause_to_checks: dict[str, set[int]],
    baseline: _Run,
    witness: pl.DataFrame,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
    executor: _Executor,
    emit: Callable[..., None],
    check_names: Callable[[set[int]], list[str]],
) -> None:
    """Verdicts for a contract whose own witness did not pass.

    Nothing here is a normal grade. Every clause below a failing baseline would
    be describing the baseline rather than itself, so only the clauses whose own
    checks rejected conforming data get a verdict, and the rest are reported
    unassessed rather than assumed fine.
    """
    blamed = {
        path
        for path, indices in clause_to_checks.items()
        if indices & (baseline.fired | baseline.errored)
    }
    for clause in clauses:
        if clause.path not in blamed:
            emit(
                clause,
                Verdict.UNASSESSED,
                "not graded: the witness did not pass, so no verdict here "
                "would describe this clause rather than the baseline",
            )
            continue

        own = clause_to_checks[clause.path]
        if own & baseline.errored:
            emit(
                clause,
                Verdict.ERRORED,
                "the check could not be evaluated on conforming data",
                check_names(own),
            )
            continue

        # Rejecting good data and passing bad data are different defects with
        # different fixes, and they are only distinguishable by running the
        # counterexample as well. A check that fires on the witness and stays
        # silent on the violation has its polarity backwards -- it is not
        # merely strict, it is inside out, and calling it over-constrained
        # would send someone to loosen a threshold that needs reversing.
        verdict, detail = (
            Verdict.OVER_CONSTRAINED,
            "the check rejects data that satisfies the contract",
        )
        try:
            inverse = mutate(witness, clause, plans, parents)
        except Ungradeable:
            pass
        else:
            probe = executor.run(
                inverse.frame, f"inverted__{clause.path.replace('/', '__')}"
            )
            if not (own & probe.fired):
                verdict, detail = (
                    Verdict.INVERTED,
                    "the check fires on conforming data and stays silent on a "
                    f"violation ({inverse.description}); its polarity is reversed",
                )
        emit(clause, verdict, detail, check_names(own))


def _grade_one_clause(
    clause: Clause,
    own: set[int],
    witness: pl.DataFrame,
    plans: dict[str, ColumnPlan],
    parents: dict[str, pl.DataFrame],
    executor: _Executor,
    column_scoped: dict[int, str],
    emit: Callable[..., None],
    check_names: Callable[[set[int]], list[str]],
) -> None:
    """One promise, broken on purpose, and what the check set did about it.

    The order of the branches is the order of the questions. Was the promise
    accepted? Could a counterexample even be built? Did anything unrelated
    break? Did the clause's own check run at all? Only after all four is
    silence from that check safe to read as silence.
    """

    if clause.accepted:
        emit(clause, Verdict.ACCEPTED, clause.accepted, check_names(own))
        return

    try:
        mutation = mutate(witness, clause, plans, parents)
    except Ungradeable as reason:
        emit(
            clause,
            Verdict.UNDEFENDED if not own else Verdict.UNGRADEABLE,
            str(reason),
            check_names(own),
        )
        return

    run = executor.run(mutation.frame, clause.path.replace("/", "__"))
    fired_own = own & run.fired
    errored_own = own & run.errored

    # A mutation that also broke checks belonging to other promises did not
    # isolate this one, and any verdict drawn from the run would be about
    # the collateral damage. Say so instead of guessing.
    collateral = (run.errored - own) | (run.absent - own)
    if collateral and not fired_own:
        emit(
            clause,
            Verdict.UNGRADEABLE,
            f"{mutation.description} -- but it also stopped "
            f"{len(collateral)} unrelated check(s) from running, so this "
            "counterexample does not isolate the promise",
            check_names(collateral),
        )
        return

    if own & run.absent and not fired_own:
        emit(
            clause,
            Verdict.ERRORED,
            f"{mutation.description} -- the clause's own check never ran, "
            "so nothing was observed",
            check_names(own & run.absent),
        )
        return

    if errored_own:
        emit(
            clause,
            Verdict.ERRORED,
            f"the check raised on the counterexample ({mutation.description}), "
            "so nothing was observed",
            check_names(errored_own),
        )
        return

    if fired_own:
        emit(
            clause,
            Verdict.SOUND,
            f"{mutation.description} -- caught",
            check_names(fired_own),
        )
        return

    if not own:
        incidental = check_names(run.fired)
        emit(
            clause,
            Verdict.UNDEFENDED,
            (
                f"nothing compiles for this promise. {mutation.description} "
                + (
                    f"was caught only incidentally by {', '.join(incidental)}"
                    if incidental
                    else "went entirely unnoticed"
                )
            ),
            incidental,
        )
        return

    # A check exists and did not fire. Whether that is silence or a
    # misdirected alarm depends on what did fire -- and only column-scoped
    # checks on other columns count, because a cell-level mutation moves
    # every table-level aggregate for reasons that are nobody's fault.
    elsewhere = {
        i for i in run.fired if i in column_scoped and column_scoped[i] != clause.column
    }
    if elsewhere and not mutation.table_scoped and clause.column is not None:
        emit(
            clause,
            Verdict.MISATTRIBUTED,
            f"{mutation.description} -- the clause's own check stayed "
            f"silent while checks on other columns fired",
            check_names(elsewhere),
        )
    else:
        emit(
            clause,
            Verdict.VACUOUS,
            f"{mutation.description} -- the check did not fire, so it "
            "cannot fail on this promise",
            check_names(own),
        )


def prove_contract(
    contract: ContractDefinition,
    workdir: Path,
    *,
    reference_paths: dict[str, str] | None = None,
    dataset_name: str = "proved_dataset",
    seed: int = 20260905,
) -> ProofResult:
    """Grade every promise the contract makes."""
    reference_paths = reference_paths or {}
    parents = {
        alias: pl.read_parquet(path)
        if str(path).endswith(".parquet")
        else pl.read_csv(path)
        for alias, path in reference_paths.items()
    }

    clauses = enumerate_clauses(contract)
    compiled: CompilationResult = compile_contract(
        contract, dataset_name=dataset_name, reference_paths=reference_paths
    )
    plans = plan_columns(clauses)

    # Which compiled checks answer which promise, and the reverse. Both built
    # from the tags the compiler wrote, so neither is a guess.
    clause_to_checks: dict[str, set[int]] = {}
    for index, check in enumerate(compiled.checks):
        for path in check.clauses:
            clause_to_checks.setdefault(path, set()).add(index)
    column_scoped = {
        index: check.column
        for index, check in enumerate(compiled.checks)
        if check.column is not None
    }

    verdicts: list[ClauseVerdict] = []

    def emit(
        clause: Clause, verdict: str, detail: str, fired: list[str] | None = None
    ) -> None:
        verdicts.append(
            ClauseVerdict(
                clause=clause.path,
                kind=clause.kind.value,
                column=clause.column,
                answered_by=_answered_by(clause),
                verdict=verdict,
                detail=detail,
                clause_digest=clause.digest,
                fired=fired or [],
            )
        )

    if not compiled.checks:
        for clause in clauses:
            emit(
                clause,
                Verdict.ACCEPTED if clause.accepted else Verdict.UNDEFENDED,
                clause.accepted or "the contract compiles to no checks at all",
            )
        return ProofResult(contract.name, contract.version, verdicts)

    try:
        witness = build_witness(clauses, seed=seed, parents=parents)
    except WitnessUnsatisfiable as reason:
        # No frame satisfies every clause at once, so no verdict below would
        # describe a clause rather than the generator. Say that, once, instead
        # of grading against something that violates the contract.
        for clause in clauses:
            emit(clause, Verdict.UNASSESSED, f"no witness could be built: {reason}")
        return ProofResult(contract.name, contract.version, verdicts)

    if witness.is_empty():
        for clause in clauses:
            emit(clause, Verdict.UNASSESSED, "no witness could be generated")
        return ProofResult(contract.name, contract.version, verdicts)

    executor = _Executor(compiled.checks, workdir)
    baseline = executor.run(witness, "witness")

    def check_names(indices: set[int]) -> list[str]:
        names: list[str] = []
        for i in sorted(indices):
            check = compiled.checks[i]
            metric = (
                check.metric if isinstance(check.metric, str) else check.metric.name
            )
            names.append(f"{check.column or '<table>'}/{metric}")
        return names

    if not baseline.clean:
        _grade_a_failing_baseline(
            clauses,
            clause_to_checks,
            baseline,
            witness,
            plans,
            parents,
            executor,
            emit,
            check_names,
        )
        return ProofResult(
            contract.name,
            contract.version,
            verdicts,
            witness_digest=_digest_frame(witness),
            baseline_failed=True,
        )

    for clause in clauses:
        _grade_one_clause(
            clause,
            clause_to_checks.get(clause.path, set()),
            witness,
            plans,
            parents,
            executor,
            column_scoped,
            emit,
            check_names,
        )

    return ProofResult(
        contract.name,
        contract.version,
        verdicts,
        witness_digest=_digest_frame(witness),
    )
