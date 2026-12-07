# Roadmap

This roadmap lists outcomes that affect users and contributors. Release dates
and commitments are tracked in milestones.

For proposed work, implementation details, and accepted changes, use
[GitHub issues](https://github.com/yzm1/heldtospec/issues) and the
[changelog](https://github.com/yzm1/heldtospec/blob/main/CHANGELOG.md).

## Release scope

The first public release covers the `heldtospec` CLI and Python library. The
statistics, ML, and LLM extensions are available from source. The
[release runbook](RELEASING.md) tracks publication and verification.

## Near-term direction

- Make repeated library runs consistent across source formats when an input
  file changes.
- Resolve relative source paths in a way that is predictable across local,
  CI, and orchestrated execution without silently changing existing configs.
- Reduce CLI startup work by loading command implementations only when needed.
- Continue registry-derived property and mutation testing around metrics,
  thresholds, planning, and persisted baselines.
- Improve generated reference material for plugins and extension authors.

## Current boundaries

HeldToSpec remains focused on local and single-host Python batch workflows. The
roadmap does not currently include a hosted control plane, transformation
engine, scheduler, distributed compute engine, or continuous stream processor.
See [Choosing HeldToSpec](CHOOSING_HELDTOSPEC.md) for the complete fit and
non-goal statement.

## Known limitations

Each of these is current behavior, pinned by a test, and waiting on a design
decision rather than a bug fix.

- **A join on a repeated key multiplies rows silently.** If the right-hand
  table of a join repeats a key, the joined dataset gains rows, and metrics
  such as `row_count` or `column_sum` describe the multiplied frame. This is
  standard join semantics; HeldToSpec does not yet offer an option to reject
  a non-unique join key.
- **A config's `metadata:` block reaches no output.** The fields are accepted
  and validated, but no result format includes them. Results identify the
  configuration only by `config_identity`, a hash.
- **`regex_match` dialect depends on the column type.** String columns are
  matched with the Rust regex engine; other column types fall back to
  Python's `re`. A few constructs differ between the two, such as POSIX
  classes like `[[:digit:]]`.
- **`pearson_r` skips Boolean, Date, Datetime and Duration columns** and
  records `None` for them without saying why.

## Completed foundations

| Outcome | Status |
|---|---|
| Publish the docs site from `main` after a strict build | The workflow builds strictly and updates the Pages branch. The release runbook checks public availability. |
| Make the README and Getting Started examples executable | **Done.** Focused tests run both examples. |
| Keep the checked-in configuration schema synchronized | **Done.** A test compares it with the Pydantic model. |
| Document the local trust model and private security-reporting path | **Done.** See [Security and trust model](SECURITY.md). |
| Establish project governance, support, maintenance, and contribution policies | **Done.** The repository publishes each policy. |

## How roadmap items become commitments

An item becomes a release commitment only when it appears in a GitHub milestone
or release plan. Completed claims should have a test, workflow, or published
artifact that demonstrates them.
