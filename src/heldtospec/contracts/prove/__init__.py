"""Grade a contract's promises by seeded violation.

`does my data pass` is what a check answers. `would the check have failed if the
data were wrong` is a different question, and this package answers it: for each
promise the contract makes, generate one dataset that satisfies every promise
and one that breaks exactly this one, run the real check set over both, and
report what the difference says about the check.
"""

from heldtospec.contracts.prove.grader import (
    ACTIONABLE,
    ClauseVerdict,
    ProofResult,
    Verdict,
    prove_contract,
)
from heldtospec.contracts.prove.operators import Mutation, Ungradeable, mutate
from heldtospec.contracts.prove.register import (
    SCHEMA_VERSION,
    GateResult,
    build_register,
    compare,
    load_register,
    write_register,
)
from heldtospec.contracts.prove.witness import build_witness, plan_columns

__all__ = [
    "ACTIONABLE",
    "SCHEMA_VERSION",
    "ClauseVerdict",
    "GateResult",
    "Mutation",
    "ProofResult",
    "Ungradeable",
    "Verdict",
    "build_register",
    "build_witness",
    "compare",
    "load_register",
    "mutate",
    "plan_columns",
    "prove_contract",
    "write_register",
]
