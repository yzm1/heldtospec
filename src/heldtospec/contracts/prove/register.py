"""The soundness register, and the gate that stops it going quietly out of date.

A register is a generated artifact, and a generated artifact goes stale in
silence. Every clause therefore records the digest of the promise it was graded
against, which makes "this verdict no longer describes this clause" a fact the
gate can establish in milliseconds rather than a thing someone notices in a
diff -- and makes it a *third* state, distinct from both ungraded and
graded-and-bad. The exit codes keep that distinction: three states, three
codes, and a caller that can tell them apart.

`expected_verdict` is what stops the honest remainder becoming a permanently
red number. Some promises genuinely cannot be counterexampled, and a report
that lists them as failures on every run is a report people learn to filter.
Recording the expectation converts them into a baseline: the gate asserts they
stay that way, and says so when one becomes gradeable, so the floor can only
rise.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from heldtospec.contracts.prove.grader import ACTIONABLE, ProofResult, Verdict

SCHEMA_VERSION = "1.0"


def build_register(result: ProofResult, *, engine: str) -> dict[str, Any]:
    """The register as it is written to disk: sorted, and free of run detail.

    No timestamp and no witness digest at the top level. Both change on every
    run without the contract or its checks having moved, and a register that
    reports a diff every time it is regenerated cannot be used as a baseline --
    the signal it exists to carry would be buried in its own noise.
    """
    counts: dict[str, int] = {}
    for verdict in result.verdicts:
        counts[verdict.verdict] = counts.get(verdict.verdict, 0) + 1

    return {
        "schema_version": SCHEMA_VERSION,
        "engine": engine,
        "contract": {"name": result.contract, "version": result.version},
        "summary": {
            "clauses": len(result.verdicts),
            "actionable": len(result.actionable),
            "by_verdict": dict(sorted(counts.items())),
        },
        "clauses": [
            {
                "clause": v.clause,
                "kind": v.kind,
                "column": v.column,
                "answered_by": v.answered_by,
                "verdict": v.verdict,
                "clause_digest": v.clause_digest,
                "detail": v.detail,
                "fired": v.fired,
            }
            for v in sorted(result.verdicts, key=lambda v: v.clause)
        ],
    }


def write_register(path: Path, register: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(register, indent=2, sort_keys=False) + "\n")


@dataclass
class Drift:
    clause: str
    kind: str
    message: str


@dataclass
class GateResult:
    """What changed between the committed register and this run."""

    regressions: list[Drift]
    stale: list[Drift]
    improvements: list[Drift]

    @property
    def ok(self) -> bool:
        return not self.regressions and not self.stale


def compare(committed: dict[str, Any], result: ProofResult) -> GateResult:
    """Diff a fresh grading against the committed baseline.

    Three outcomes are kept apart deliberately. A *stale* clause is one whose
    promise has changed since it was graded: the recorded verdict is not wrong,
    it is about something else, and treating it as a pass would let a contract
    be edited out from under its own evidence. A *regression* is a promise that
    was defended and is not any more. An *improvement* is a clause doing better
    than its recorded expectation, which is not a failure but does mean the
    baseline is looser than it needs to be.
    """
    baseline = {c["clause"]: c for c in committed.get("clauses", [])}
    regressions: list[Drift] = []
    stale: list[Drift] = []
    improvements: list[Drift] = []

    for current in result.verdicts:
        previous = baseline.pop(current.clause, None)

        if previous is None:
            if current.verdict in ACTIONABLE:
                regressions.append(
                    Drift(
                        current.clause,
                        "new",
                        f"new promise {current.clause} is {current.verdict}: "
                        f"{current.detail}",
                    )
                )
            continue

        if previous.get("clause_digest") != current.clause_digest:
            stale.append(
                Drift(
                    current.clause,
                    "stale",
                    f"{current.clause} has changed since it was graded; the "
                    f"recorded verdict ({previous.get('verdict')}) describes a "
                    "different promise. Regenerate the register.",
                )
            )
            continue

        expected = previous.get("expected_verdict") or previous.get("verdict")
        if current.verdict == expected:
            continue

        was_ok = expected not in ACTIONABLE
        now_ok = current.verdict not in ACTIONABLE
        if was_ok and not now_ok:
            regressions.append(
                Drift(
                    current.clause,
                    "regression",
                    f"{current.clause} was {expected} and is now "
                    f"{current.verdict}: {current.detail}",
                )
            )
        elif not was_ok and now_ok:
            improvements.append(
                Drift(
                    current.clause,
                    "improvement",
                    f"{current.clause} was {expected} and is now "
                    f"{current.verdict}. Update the register so the baseline "
                    "cannot slip back.",
                )
            )
        # `and` here is provably interchangeable with `or`, and the mutant is
        # left rather than killed. This branch is reached only when the two
        # above did not fire, which excludes exactly the mixed cases: either
        # both states are acceptable or both are defects, and `not a and not b`
        # equals `not a or not b` whenever a == b.
        elif not was_ok and not now_ok:
            # Both states are defects, and they are different ones. Passing
            # here would make `expected_verdict` a way to silence a clause
            # permanently rather than pin it: record `undefended`, and a later
            # broken check that turns it `vacuous` would slip through green.
            # An expectation names one verdict, and any other defect is
            # reported.
            #
            # Two *acceptable* states differing -- `ungradeable` becoming
            # `sound`, say -- deliberately falls through to nothing. Neither is
            # a defect, the next write refreshes the record, and the change is
            # already visible in the run's own ungraded count. Failing a gate
            # on it would be noise.
            regressions.append(
                Drift(
                    current.clause,
                    "changed",
                    f"{current.clause} was recorded as {expected} and is now "
                    f"{current.verdict}. Both need work, but the register no "
                    f"longer describes the clause: {current.detail}",
                )
            )

    for orphan, previous in baseline.items():
        stale.append(
            Drift(
                orphan,
                "removed",
                f"{orphan} is in the register but the contract no longer "
                f"promises it (was {previous.get('verdict')}). Regenerate.",
            )
        )

    return GateResult(regressions=regressions, stale=stale, improvements=improvements)


def load_register(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


__all__ = [
    "SCHEMA_VERSION",
    "Drift",
    "GateResult",
    "Verdict",
    "build_register",
    "compare",
    "load_register",
    "write_register",
]
