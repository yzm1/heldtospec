# Roadmap

HeldToSpec is preparing for its first public release. This roadmap lists
outcomes that affect users and contributors; it is not a promise of dates or a
complete issue tracker.

For proposed work, implementation details, and accepted changes, use
[GitHub issues](https://github.com/yzm1/heldtospec/issues) and the
[changelog](https://github.com/yzm1/heldtospec/blob/main/CHANGELOG.md).

## Before the first release

- **Stabilize the automation contract.** Choose one canonical versioned result
  envelope, publish its schema, and clearly distinguish it from tabular exports.
- **Remove unnecessary pre-release compatibility paths.** Review deprecated
  configuration vocabulary, metric aliases, and public exceptions before users
  depend on them.
- **Complete public documentation.** Keep CLI and configuration reference
  coverage derived from the implementation and verify every advertised example.
- **Verify release operations.** Exercise the signed tag, artifact, provenance,
  vulnerability-reporting, and recovery procedures in a release rehearsal.
- **Publish extension packages deliberately.** Decide whether `heldtospec-ml`
  and `heldtospec-llm` ship with the core project or remain source-only at the
  first release.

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

## Completed foundations

| Outcome | Status |
|---|---|
| Publish the docs site from `main` after a strict build | **Done.** The documentation workflow deploys to GitHub Pages. |
| Make the README and Getting Started examples executable | **Done.** Focused tests run both examples. |
| Keep the checked-in configuration schema synchronized | **Done.** A test compares it with the Pydantic model. |
| Document the local trust model and private security-reporting path | **Done.** See [Security and trust model](SECURITY.md). |
| Establish project governance, support, maintenance, and contribution policies | **Done.** The repository publishes each policy. |

## How roadmap items become commitments

An item becomes a release commitment only when it appears in a GitHub milestone
or release plan. Completed claims should have a test, workflow, or published
artifact that demonstrates them.
