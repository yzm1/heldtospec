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
