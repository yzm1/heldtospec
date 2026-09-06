# `contract prove` — would your contract notice?

`heldtospec contract verify` answers *does my data pass*. It cannot tell you
whether the check would have failed had the data been wrong, and those are
different facts. A range whose bounds were typed as placeholders passes forever
and catches nothing; so does a foreign key nothing ever compiled.

`contract prove` answers the second question. For every promise the contract
makes it generates one dataset satisfying all of them and one breaking exactly
this one on its boundary, runs the real check set over both, and reports what
the difference says.

```console
$ heldtospec contract prove orders.yaml --reference customers=customers.parquet
┌─────────────┬─────────────┬────────────────────────┬────────────────────────────┐
│ verdict     │ answered by │ clause                 │ what happened              │
├─────────────┼─────────────┼────────────────────────┼────────────────────────────┤
│ sound       │ checker     │ order_id/not_null      │ one cell set null -- caught│
│ sound       │ checker     │ amount/range_max       │ one cell at 100.0001 …     │
│ undefended  │ checker     │ customer_id/references │ nothing compiles for this  │
│             │             │                        │ promise                    │
└─────────────┴─────────────┴────────────────────────┴────────────────────────────┘
14 promises · 13 defended · 1 actionable · 0 not graded
```

## The verdicts

| Verdict | Witness | Counterexample | What to do |
|---|---|---|---|
| `sound` | pass | fail | Nothing. |
| `vacuous` | pass | pass | A check exists and cannot fail. Fix the threshold. |
| `over_constrained` | fail | fail | The check rejects conforming data. |
| `inverted` | fail | pass | Wrong polarity. Highest severity. |
| `undefended` | — | — | No check was built. Wire it, or accept it. |
| `misattributed` | pass | fail | A check fired, but not this clause's. Scope it. |

Three further states are reported and counted **apart from** the verdicts:

- `accepted` — you declared it deliberately undefended, with a reason.
- `ungradeable` — no counterexample operator exists (an arbitrary `expr`), or
  the mutation could not be isolated from other promises.
- `errored` / `unassessed` — the check raised, never ran, or the witness itself
  failed, so nothing was observed.

The last two are not failures and they are not passes. Folding them into either
column is how a report starts flattering itself.

## Accepting a promise

Four of the five `answered_by` kinds are computed from the artifacts. Only
`accepted` has to be written down, because nothing in a repository can
distinguish a promise nobody got round to from one deliberately left alone.

```yaml
columns:
  - name: customer_id
    type: Int64
    references: customers.id
    accepted:
      references: "parent lives in another warehouse; checked by the loader"
```

Keyed by clause kind, so accepting the foreign key does not quietly accept the
column's other promises too.

## The ratchet

```console
$ heldtospec contract prove orders.yaml --register soundness.json   # write
$ heldtospec contract prove orders.yaml --check                     # gate
```

Three exit codes, because there are three outcomes:

| Code | Meaning |
|---|---|
| `0` | Every promise defended or accounted for. |
| `3` | A promise lost its defence, or a new undefended one appeared. |
| `4` | The register is stale, or a clause could not be graded. |

`4` is deliberately not folded into `3`. *Something is wrong* and *I could not
look* call for different people. A stale register is one whose clause digests no
longer match the contract: the recorded verdicts are not wrong, they are about
promises that have since changed, and treating them as passes would let a
contract be edited out from under its own evidence.

## Pinning what cannot be fixed

Some promises genuinely cannot be counterexampled: an arbitrary `expr`, a
parent table that lives in another warehouse, a violation the storage type
cannot represent. Listed as failures on every run, they become a number people
learn to filter — and a report nobody reads protects nothing.

Record the expectation in the register instead, and the gate holds it as a
baseline:

```json
{
  "clause": "notes/expr",
  "verdict": "ungradeable",
  "expected_verdict": "ungradeable",
  "reason": "counterexample needs a hand-written fixture; see fixtures/notes_bad.parquet"
}
```

An expectation **pins one verdict**. It is not a mute button:

| Recorded | Now | Gate |
|---|---|---|
| `undefended` (expected) | `undefended` | passes — this is the baseline |
| `undefended` (expected) | `sound` | passes, reported as an improvement so the floor can rise |
| `undefended` (expected) | `vacuous` | **fails** — a different defect, and the record no longer describes the clause |
| `sound` | `undefended` | **fails** — an expectation cannot pre-authorise losing a defence |

That third row is the point. `undefended` means no check was built; `vacuous`
means one was and it cannot fail. Somebody added a check that does not work,
and a pin that accepted any bad verdict would call that unchanged.

## Grading a dbt project

dbt's four generic tests are the same promises under other names. The adapter
reads `manifest.json` — dbt's own compiled account of the project, so nothing is
re-parsed out of YAML — seeds a witness and each counterexample into a shadow
project, and runs the real `dbt test` under `dbt-duckdb`.

```python
from pathlib import Path
from heldtospec.contracts.prove.dbt import read_manifest, survey, grade_model

project = read_manifest(Path("target/manifest.json"))
print(survey(project).untested_columns)  # documented, checked by nothing

orders = next(m for m in project.models.values() if m.name == "orders")
for verdict in grade_model(orders, Path(".prove")):
    print(verdict.verdict, verdict.clause, verdict.detail)
```

The test's own dbt config travels with it. `severity: warn` reports a violation
and lets the build through, so a promise defended only by a warning grades
`vacuous` — rebuilding the test without its config would grade a test the
project does not have.

Without dbt on `PATH`, execution verdicts come back `unassessed`. Not sound, not
vacuous: a grader that downgrades to guessing when its instrument is missing
produces exactly the false confidence it exists to remove.

## What the number does not say

The score is an **upper bound on decoration, never a lower bound on
protection**. Proving a check cannot fire is a valid negative result. Proving it
can fire on a generated frame is not a guarantee it will on a 400-column
production table with nulls-as-empty-strings and a partition predicate that
excludes the bad rows.

Read the output as *at least this many promises are undefended*. It does not say
what share of your data is protected, and it is not built to.

## Notes

- Every generated dataset is written to a path of its own. `SchemaCache` is
  enabled by default and keyed by path, so reusing one filename serves a cached
  layout for a file whose schema has since changed — which surfaces as parquet
  reader errors attributed to whichever check touched the column first, and
  reads exactly like a checker defect.
- The witness is checked before anything is graded. If it fails, the clauses
  whose checks rejected it are reported `over_constrained` and everything else
  is `unassessed` — a verdict read against a failing baseline describes the
  baseline.
- Counterexamples sit on the boundary: `101` for `max: 100`, not a billion. An
  off-by-one on a threshold is the commonest real defect in a rule set, and it
  is only visible at the edge.

## Known limits

- **`misattributed` is currently unreachable from a contract.** With per-column
  scoping as it stands, a column-scoped check reads its own column, so a
  mutation elsewhere has nothing to make it fire. The verdict exists because
  `mapper.py` records having shipped the scoping bug once; its decision rule is
  tested directly rather than end-to-end, and it guards a regression rather
  than a live condition.
- **Arbitrary `expr` and ODCS `type: sql`/`text`/`custom` rules grade
  `ungradeable`.** Generating a counterexample for an arbitrary predicate is
  undecidable in general. They stay in the denominator so a contract full of
  hand-written SQL cannot look fully covered by virtue of the tool being unable
  to look at it.
- **`answered_by: type` is a claim about the store, not a verification of it.**
  It is computed from ODCS `servers[].type`; nothing yet reads live DDL to
  confirm the constraint is really there.
- **A type counterexample re-types the column and can break other promises.**
  Where it does, the clause grades `ungradeable` with the reason, rather than
  producing a verdict conditioned on collateral damage.
- **The rate is unmeasured.** How often clauses in real production contracts
  come back undefended or vacuous has not been established. That measurement is
  what the dbt adapter exists to make possible, and no claim here depends on a
  number that has not been taken.
