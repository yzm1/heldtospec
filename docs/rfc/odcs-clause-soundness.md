# RFC draft: clause soundness in ODCS

**Status:** draft, not submitted
**Target:** Open Data Contract Standard (Bitol, Linux Foundation), v3.1.0+
**Mechanism:** `customProperties`, no change to any existing field
**Reference implementation:** `heldtospec contract prove`
**Drafted:** 5 September 2026

---

## Summary

A data contract states what a dataset must look like. Tooling built on ODCS
executes those statements against data and reports whether the data conformed.
No tool reports whether a rule *would have failed* had the data not conformed.

This RFC proposes one `customProperties` key, `soundness`, that records the
answer per clause, together with the digest of the clause it was established
against. It adds no new top-level section, changes no existing field, and is
ignorable by any consumer that does not implement it.

## Motivation

The two questions are different and only one is currently answerable.

```yaml
quality:
  - type: library
    metric: invalidValues
    arguments:
      validValues: [open, closed, cancelled, pending, archived, unknown, other]
```

This rule passes. It will keep passing. Whether it can ever fail depends on
whether the column's domain is a strict subset of that list, which no execution
against conforming data can reveal. The same shape appears as a range whose
bounds were typed as placeholders, a freshness SLA pointed at a timestamp
column that is never populated, and a referential rule against a parent that is
empty in the environment where it runs.

Formal verification separated these questions in the 1990s and has shipped
tooling for both since: coverage mutates the system and asks whether a property
notices; **vacuity mutates the specification and asks whether the property says
anything at all**. Hardware verification suites report both as standard. The
data contract ecosystem currently reports neither.

The consequence is specific to contracts rather than to tests in general. A
decorative unit test costs a developer's confidence. A decorative contract
clause is a **written promise to a downstream consumer**, published in generated
documentation and relied on by teams who did not write it. Somebody is building
on it. The contract is the artifact that says so.

## Design

### The verdict

For each clause, generate one dataset satisfying every clause and one breaking
exactly this clause on its boundary, run the contract's own rules over both, and
classify:

| Verdict | Witness | Counterexample | Meaning |
|---|---|---|---|
| `sound` | pass | fail | The rule catches the violation. |
| `vacuous` | pass | pass | A rule exists and cannot fail on this promise. |
| `over_constrained` | fail | fail | The rule rejects conforming data. |
| `inverted` | fail | pass | Wrong polarity. |
| `undefended` | — | — | No rule was compiled for the clause. |
| `misattributed` | pass | fail | A rule fired, but not this clause's. |

And four states that are explicitly **not** verdicts, counted separately
everywhere: `accepted` (declared deliberately undefended, with a reason),
`ungradeable` (no counterexample operator exists — `type: sql`, `text` and
`custom` rules fall here), `errored` (the rule raised, so nothing was
observed), and `unassessed` (the witness itself failed, so any verdict here
would describe the baseline rather than the clause). Collapsing any of these
into `sound` is the failure mode the proposal exists to prevent: a report that
cannot distinguish "this promise is kept" from "nobody looked" is the report
everyone already has.

### The record

```yaml
schema:
  - name: orders
    properties:
      - name: customer_id
        logicalType: integer
        quality:
          - type: library
            metric: invalidValues
        customProperties:
          - property: soundness
            description: >-
              Whether this promise's rule would fail if the promise were
              broken, established by running it against a seeded violation.
            value:
              clause: customer_id/allowed_values
              answered_by: checker
              verdict: sound
              engine: heldtospec 0.4.0
              clause_digest: sha256:9f21c4a8b3e10d72
```

`clause_digest` is what makes the record falsifiable. A verdict pinned to a
digest that no longer matches the clause is not wrong — it is about a different
promise. That is a third state, distinct from ungraded and from
graded-and-failing, and a gate can establish it in milliseconds without
regenerating anything.

### `answered_by`

Which kind of artifact keeps the promise: `type`, `checker`, `test`, `runtime`,
or `accepted`.

Four of the five are **computed, not declared**. Asking an author to restate
what a tool can observe is a tax paid in wrong answers, and a field that
defaults silently swallows the signal it exists to carry. Only `accepted` is
written by a person, because whether a promise is *deliberately* unprotected is
not observable from any artifact.

ODCS is what makes `type` computable at all, and this is the part of the
proposal that could not be built on any other format. Whether the store keeps a
promise is a property of **where the data lives**, not of the clause: the same
`required: true` is a column constraint against `postgres` and a hope against
`s3`. `servers[].type` is the only place that is written down.

A contract whose servers are all database types answers `required`, `unique`
and a declared type with `type`. One whose servers include any of `s3`, `local`,
`azure`, `sftp`, `glue`, `kinesis`, `pubsub`, `kafka` or `api` does not — and a
**mixed** deployment resolves to `checker`, because the deployment where the
promise is not kept is the one the answer has to describe.

### `expected_verdict`

Some promises cannot be counterexampled: an arbitrary SQL rule, a clause about
a column that does not exist yet, a violation unrepresentable in the storage
type. A report that lists these as failures on every run is a report people
learn to filter.

```yaml
          - property: soundness
            value:
              clause: notes/expr
              verdict: ungradeable
              expected_verdict: ungradeable
              reason: >-
                counterexample requires a hand-written fixture; see
                fixtures/notes_malformed.parquet
```

A gate then asserts the clause stays that way, and reports when one becomes
gradeable so the baseline can be tightened. The floor can only rise.

## What this deliberately does not claim

The number is an **upper bound on decoration, never a lower bound on
protection**. Proving a rule *cannot* fire is a valid negative result. Proving
it *can* fire on a synthetic frame is not a guarantee it will on a
400-column production table with nulls-as-empty-strings and a partition
predicate that excludes the bad rows. Conforming implementations should report
"at least N clauses are undefended" and must not report a protection
percentage.

`misattributed` is defined only over column-scoped rules with cell-level
mutations. A single-cell change legitimately moves every table-level aggregate,
so a row-count rule firing on a mutated column is correct behaviour, and
reporting it as misattribution would produce false findings on most contracts.

## Compatibility

- No existing field changes. No new top-level section.
- `customProperties` is already defined at property, schema-object and contract
  level, and its `value` is typed `any`.
- A consumer that does not implement this sees an unrecognised custom property,
  which the standard already requires it to tolerate.
- The record is machine-generated. Authors write only `accepted` reasons and
  `expected_verdict` baselines.

## Prior art

- **Vacuity detection**, Beer, Ben-David, Eisner and Rodeh (1997); Kupferman and
  Vardi. The vacuity/coverage dual is the direct ancestor of the
  witness/counterexample pair.
- **Formal coverage in hardware verification** — checker and cone-of-influence
  coverage, over-constraint detection — is this proposal's mechanism, shipped
  commercially for two decades in a different field.
- **dbt unit tests** (`given`/`expect`, dbt 1.8+) apply the same shape one layer
  down, to transformation logic rather than to the rules over its output.
- **Great Expectations custom-Expectation example cases** require library
  contributors to supply passing and failing data per Expectation class. The
  mechanism exists there; it is applied to the library's own implementations and
  not to the suites users write.

## Open questions for the working group

1. **Placement.** Per-property `customProperties` keeps the verdict next to the
   promise, at the cost of scattering the register. A single contract-level
   block would be easier to diff. This draft chooses locality; the alternative
   is defensible.
2. **Should `answered_by` be normative independently of soundness?** It is
   useful on its own — a contract that knows which promises its store enforces
   can skip running rules for them — and does not require a grader.
3. **Rule-level or clause-level.** This draft records against clauses, because
   one ODCS rule can answer several promises and one promise can be answered by
   several rules. Recording against `quality[].id` would be closer to the
   existing model and would lose that distinction.
4. **Whether `severity: warn` should count as defended.** A rule that reports
   and lets the pipeline through does not stop bad data. The reference
   implementation grades it `vacuous`; this is a judgment the working group
   should confirm or reject explicitly, because it materially changes reported
   numbers on projects that use `warn` widely.

## Status of the evidence

The mechanism is implemented and runs. What is **not** established is the rate:
how often clauses in real production contracts come back undefended or vacuous.
A figure of roughly 20% of industrial specifications passing vacuously
circulates in secondary literature for hardware verification; it could not be
verified in a primary source and is not relied on here.

Measuring the rate on real projects is the work this draft should not be
submitted without. Submitting a standards extension for a problem whose size
nobody has measured would be asking a working group to take on faith exactly
the kind of unevidenced claim the extension exists to detect.
