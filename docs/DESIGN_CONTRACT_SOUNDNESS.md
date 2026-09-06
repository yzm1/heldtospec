# Design: clause soundness

*Status: implemented. Written as a design, revised against what building it
actually established. Where the two disagree, the build wins and the change is
recorded here rather than quietly absorbed.*

## The question

`contract verify` answers **does my data pass**. It cannot answer **would the
check have failed had the data been wrong**, and those are different facts.

```yaml
constraints:
  min: 0
  max: 999999999   # typed as a placeholder, never revisited
```

This passes. It will keep passing. Nothing in a run against conforming data can
distinguish it from a bound someone thought about. The same shape appears as a
freshness SLA pointed at a column that is never populated, a foreign key that
compiles to nothing, and a test configured to warn rather than fail.

## Prior art

Formal verification separated these questions in the 1990s and has shipped
tooling for both since. The dual, from Kupferman and Vardi: **coverage mutates
the system** and asks whether a property notices; **vacuity mutates the
specification** and asks whether the property says anything at all. Hardware
verification suites report checker coverage and over-constraint as standard.

A figure of roughly 20% of industrial specifications passing vacuously
circulates in secondary literature. It could not be verified in a primary source
and nothing here depends on it.

The data tooling ecosystem reports neither side of the dual. Data Contract CLI's
README states it has no command that validates quality rules themselves, only
ones that execute them against data. Great Expectations' guidance for "would my
expectations catch bad data" is to run `batch.validate()` on a sample and look at
it; their blog names the limit and proposes code review as the remedy.

Notably, the mechanism exists in that ecosystem one layer up: GX requires
contributors of a *custom Expectation* to supply passing and failing example
data for the class. The library grades its own implementations with seeded
violations and gives users nothing for the suites they write.

## Why it was cheap here

Two halves already shipped and had never been joined.

- `contracts/mapper.py` compiles a clause into a check.
- `generate/` synthesises data from a `ColumnSpec`, with strategies for numeric,
  string, temporal and boolean columns.

`ColumnSpec` and `ColumnDefinition` are near-isomorphic — both carry
`nullable`, `unique`, bounds, an allowed set, a regex and `references` — and
`generate/planner.py` already carried a comment noting it consumes what the
mapper emits. The missing piece was a mutation operator per clause kind.

This is why the work was days rather than months. It is *not* a moat: Data
Caterer already generates synthetic data from contract metadata, so the
generation half is available off the shelf to anyone. What was in-process here,
and nowhere else, is both halves together.

## The exhibit that motivated it

`contract_to_checks` sorted promises into three tiers and had a name for one.

| Tier | Handling | Example |
|---|---|---|
| Enforced | becomes a check | `nullable`, `unique`, `allowed_values`, bounds, regex, `schema_match`, freshness, `min_rows` |
| Known unenforceable | `logger.warning` | `sla.quality.min_validity`; a check naming a metric with no expected value |
| Published, defended by nothing | *nothing* | `references` |

Tier 3 is the sharp one. `docs_generator.py` renders `references` to consumers
as **"Foreign Key: References customers.id"**, and
`metrics/cross_table/integrity.py` has implemented orphan rate and parent
coverage since before contracts existed. The compiler never connected them. A
contract could publish the guarantee, lint clean, verify clean, and be protected
by nothing — reproduced by execution: one orphan key, exit 0.

Tier 2's second line — *"names metric X with no expected value, so it cannot
fail"* — was already a vacuity detector, reporting to a channel that scrolls
past. The design generalises that branch and gives it somewhere to go.

## Architecture

### Enumerate before compiling

`contracts/clauses.py` reads the contract and lists what it promised.
`compile_contract` reports what it built. **Neither is derived from the other**,
so a promise the compiler forgets cannot hide behind the compiler's own account
of itself — and a check claiming a clause the register does not contain is
reported as drift, from the other side of the same reconciliation.

Attribution is by tag written at emission, never by matching column and metric
names. This matters concretely: a column's own `not_null` and a table-wide null
share both compile to `column_null_percentage` on the same column, so
name-matching would credit one clause with the other's protection.

### Witness and counterexample

One witness per contract satisfying every mechanical clause; one counterexample
per clause breaking exactly that one, on the boundary.

Two properties make a mutation a grade rather than a smoke test:

- **It sits on the boundary.** `101` for `max: 100`, not a billion. A check
  written `>=` where the contract means `>` passes every gross violation and
  fails only at the edge. Integers move by exactly one; floats by a relative
  epsilon, because a check that misses a 1e-16 excursion is not defective in any
  sense a data team would act on, and reporting it vacuous would be a false
  accusation.
- **It moves one cell.** Rebuilding the frame would change every aggregate at
  once and make attribution guesswork.

### Operators

One per mechanical clause kind. Anything outside this table grades
`ungradeable` rather than sound — a contract full of hand-written SQL must not
look covered by virtue of the tool being unable to look at it.

| Clause | Counterexample |
|---|---|
| `not_null` | one cell set null |
| `unique` | one cell copied from its neighbour; row count unchanged |
| `allowed_values` | one cell set outside the set |
| `range_min` / `range_max` | one cell one step past the bound |
| `regex` | one cell the pattern rejects, probed least-disturbing first |
| `type` | the column re-typed to a lossless neighbour, values intact |
| `references` | one key absent from the parent |
| `min_rows` | one row dropped |
| `max_null_percentage` | nulls to exactly one row over the share |
| `freshness` | every row aged one unit past the limit |

The last three are table-scoped by nature: their violation *is* a property of
the whole frame, so they are excluded from the column-scoping judgment rather
than reported misattributed.

### Verdicts

| Verdict | W | C | Meaning |
|---|---|---|---|
| `sound` | pass | fail | The check catches the violation. |
| `vacuous` | pass | pass | A check exists and cannot fail. |
| `over_constrained` | fail | fail | The check rejects conforming data. |
| `inverted` | fail | pass | Wrong polarity. |
| `undefended` | — | — | No check was built. |
| `misattributed` | pass | fail | A check fired, but not this clause's. |

Plus three states counted **apart** from verdicts everywhere: `accepted`,
`ungradeable`, `errored`/`unassessed`. Collapsing any of them into `sound` is
the failure the whole design exists to prevent.

### Only `accepted` is declared

Four of the five `answered_by` kinds are computed. Asking an author to restate
what a tool can observe is a tax paid in wrong answers, and a field that
defaults silently swallows the signal it carries. Whether a promise is
*deliberately* unprotected is not observable from any artifact, so that one is
written by a person — keyed by clause kind, so accepting a foreign key does not
quietly accept the uniqueness beside it.

`answered_by: type` needs ODCS. Whether the store keeps a promise is a property
of **where the data lives**: the same `required: true` is a column constraint
against `postgres` and a hope against `s3`. `servers[].type` is the only place
that is written down, and a mixed deployment resolves to `checker` because the
deployment where the promise is not kept is the one the answer has to describe.

### The register ratchets

Every verdict carries the digest of the clause it was graded against, so
"stale" is a third state establishable in milliseconds. Three exit codes:
`0` clean, `3` a lost defence, `4` stale or ungradeable. `4` is deliberately not
folded into `3` — *something is wrong* and *I could not look* call for different
people.

The register carries no timestamp and no witness digest. A baseline that reports
a diff on every regeneration cannot be used as a baseline.

## Revisions the build forced

Ten things in the original design turned out to be wrong. They are recorded
because a design that quietly absorbs its own corrections teaches nothing.

**1. `misattributed` is unreachable from a contract.** The design called it the
verdict no competitor could add later. With correct per-column scoping a check
reads its own column, so a mutation elsewhere has nothing to make it fire —
every attempt to construct one grades `vacuous`, correctly. Its decision rule is
unit-tested and it guards a regression `mapper.py` records having shipped once,
but it is not a live finding class. The design overclaimed.

**2. A type counterexample cannot be isolated in general.** Casting `String` to
`Int64` nulls every value, breaking the column's `not_null` and
`allowed_values` alongside its type. Fixed with value-preserving swaps
(`String→Categorical`, `Int64→Float64`), and where even that breaks something
else the clause grades `ungradeable` with the reason rather than producing a
verdict conditioned on collateral damage.

**3. The pipeline stops scheduling tasks after one raises.** A check later in
the list simply never runs, and its absence from the results is
indistinguishable at a glance from having run and stayed quiet. Reading that
silence as "did not fire" would report a working check vacuous. `_Run` now
tracks `absent` separately.

**4. Same-path reuse corrupts reads.** `SchemaCache` is on by default and keyed
by path, so writing every generated dataset to one filename serves a cached
layout for a file whose schema has changed. It surfaces as parquet reader errors
attributed to whichever check touched the column first — and read without
knowing the cause, looks exactly like a checker defect. Unique paths are now a
requirement, not hygiene.

**5. `inverted` was a verdict nothing emitted.** It was exported, counted as an
actionable defect and documented, and no branch in the grader could produce it —
found by running an obligation survey over this package's own tests rather than
by reading the code. The baseline-failure path now runs the counterexample for a
clause whose check rejected the witness, so a reversed comparison is separated
from a merely strict one. A test asserts every verdict in `ACTIONABLE` is
produced by some test, so the gap cannot reopen.

**6. Rebuilding a dbt test drops its config.** `severity: warn` reports a
violation and lets the build through. A shadow project that omitted it graded
every warn-severity test `sound` — systematically flattering, and invisible
without a project that used one. Behavioural config now travels with the test.

**7. `expected_verdict` was a silencer, not a pin.** Described three times in
the RFC as the mechanism that turns an unfixable finding into a ratchet,
implemented, and covered by no test — found by surveying this package's
documented promises against its suite. It also did not work: an expectation for
one actionable verdict silently accepted *any* other actionable verdict, so a
clause recorded `undefended` would pass the gate after a later broken check
turned it `vacuous`. An expectation now names one verdict; two *acceptable*
states differing still falls through, because neither is a defect and the run's
own ungraded count already shows it.

**8. `undefended_share` flattered an empty project.** It returned 0.0 when a
dbt project documented no columns at all — the same number a fully-tested
project gets, and the same green on any report. Found by probing the guard that
was there to prevent a division by zero, which turned out to prevent the crash
and cause the conflation. It returns `None` now: a survey that cannot
distinguish "nothing is undefended" from "nothing was assessed" has no standing
to report that distinction about anyone else.

**9. A type counterexample accused a working check.** Pointing the tool at its
own worked contract produced `vacuous` on `placed_at/type`. The check was
right: `_TYPE_SWAPS` re-typed `Datetime(us)` to `Datetime(ms)`, and a contract
declaring `type: Datetime` deliberately accepts every parameterisation of it —
so the counterexample violated nothing and the check was correct to stay quiet.
Lossless was necessary and not sufficient; a candidate must also be a type the
*declared string* rejects. The operator now walks candidates until one is
genuinely refused, and gives up with the reasons rather than blaming a check.
Found by proving a realistic contract, which is what a worked example is for.

**10. The witness padded a shortfall and the user got blamed.** A column
declared unique whose regex has fewer inhabitants than the frame has rows
cannot be satisfied; the generator filled the gap by repeating a value,
producing a witness that violated the `unique` clause it was built from. The
uniqueness check then fired on the baseline and was reported
`over_constrained` — a working check accused of rejecting conforming data
because the generator could not produce any. It raises `WitnessUnsatisfiable`
now, and the grader reports every clause `unassessed` with the reason.

Found by mutation testing the generator, which scored **46.3%**: the padding
branch was unreachable from any fixture, so nothing in the suite had ever run
it. Eleven targeted tests and this fix took it to a measured **78.9%**.

Getting a *measurement* took a second fix. The run kept reporting 80% while
refusing to record it — one mutant of the retry loop's `while` condition ran
past the 300-second limit, which the runner counts as killed without evidence
and declines to write down. No time limit answers that: a generator that can
spin forever on a pathological pattern is a hazard whatever the cause. The loop
is now a counted `for`, which cannot be mutated into a non-terminating one, and
the score is real rather than an upper bound.

The eight remaining survivors are arithmetic no assertion can distinguish — a
`<` that differs only when two equal values are compared and both branches
assign the same result, a retry budget never exhausted, a re-cycle whose output
is identical to its input.

## Adapters

**Invoke, never emulate.** Deciding here how `accepted_values` treats nulls
would mean owning a copy of dbt's semantics that is always slightly out of date
and always wrong in a way nobody notices. The dbt adapter reads `manifest.json`
— dbt's own compiled account of the project — seeds a witness and each
counterexample into a shadow project, and runs the real `dbt test` under
`dbt-duckdb`.

Without dbt installed, the structural half still answers (which documented
columns carry no test) and every execution verdict is `unassessed`. A grader
that downgrades to guessing when its instrument is missing produces exactly the
false confidence it exists to remove.

## Standing on ODCS

The register rides in `customProperties`. ODCS v3.1.0 is Linux Foundation
governed under Bitol and is what survived the standards shake-out — the older
Data Contract Specification is deprecated in its favour with tooling support
through end-2026. A rival format would make this tool one more thing to be
locked into.

The extension is drafted at [`rfc/odcs-clause-soundness.md`](rfc/odcs-clause-soundness.md)
and is **not submitted**. Submitting a standards extension for a problem whose
size nobody has measured would ask a working group to take on faith exactly the
kind of unevidenced claim the extension exists to detect.

## What is not claimed

- **An upper bound on decoration, never a lower bound on protection.** Proving a
  check *cannot* fire is a valid negative result. Proving it *can* fire on a
  generated frame is not a guarantee it will on a 400-column production table
  with nulls-as-empty-strings and a partition predicate that excludes the bad
  rows. Reports read "at least N clauses are undefended".
- **The rate is unmeasured.** How often clauses in real production contracts
  come back undefended or vacuous has not been established. The dbt adapter
  exists to make that measurable; until it is measured, no claim here rests on
  it.
- **Nothing about anomaly detection.** A team running only learned baselines has
  no declared promises to grade.

## Open

- A threshold for "worth a CI slot", derived from a real sample rather than
  chosen for rhetoric.
- Verifying `answered_by: type` against live DDL rather than inferring it from
  the server type.
- Counterexamples for arbitrary predicates. Currently `ungradeable`; a
  user-supplied fixture pair is the intended escape hatch.
