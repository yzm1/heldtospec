# 3. Defer interactive builder

Date: 2024-05-22

## Status

Superseded. The deferral ended when interactive configuration shipped.

Note (0.4.0): `heldtospec init` runs an interactive wizard (Rich prompts), and
`heldtospec --build-config` runs a `questionary`-based builder. `questionary`
is a core dependency.

## Context

The v0.1 plan included an interactive builder for generating YAML
configuration files. The initial implementation proved brittle and added
significant complexity while the core configuration schema still changed.

## Decision

We decided to remove the interactive builder from the v0.2 release scope. It will be re-introduced in a later version (targeted for v1.0) using a robust library like `questionary`.

## Consequences

### Positive
- Reduces immediate maintenance burden.
- Allows the configuration schema to stabilize before building tooling around it.
- Focuses development effort on core validation and execution logic.

### Negative
- New users must manually author YAML configuration files, which has a steeper learning curve.
- Lack of a "quick start" wizard.
