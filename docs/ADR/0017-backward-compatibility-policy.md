# 17. Backward compatibility policy

Date: 2026-01-04

## Status

Superseded in part by [ADR-0023](0023-dsl-v2.md) and
[ADR-0029](0029-rename-view-strategies-to-scope.md).

Note (0.4.0): the code no longer contains the shims listed below. The
configuration models still accept legacy spellings as aliases: `view`,
`data_sources`, `analysis_tasks`, `default_metrics` and the older scope names.
`heldtospec migrate config` upgrades older config versions.

## Context

HeldToSpec has accumulated backward compatibility code:
- `src/heldtospec/view_strategies.py` - deprecated import shim
- `src/heldtospec/views/legacy.py` - duplicate compat module
- `DEPRECATED_STRATEGIES` dict with old strategy names
- `param_schema` alias in `@register` decorator
- `cli/migrate.py` for config migration

This compat code:
1. Increases maintenance burden
2. Confuses new users with multiple ways to do things
3. Adds test surface area

## Decision

**Remove all backward compatibility shims.**

Rationale:
- At the time (January 2026), HeldToSpec had a single user, its author
- No external users means no breaking change pain
- Clean API is more valuable than migration support
- Simpler codebase enables faster iteration

### Removal checklist

| Item | Action |
|------|--------|
| `src/heldtospec/view_strategies.py` | Delete |
| `src/heldtospec/views/legacy.py` | Delete |
| `DEPRECATED_STRATEGIES` in `views/strategies.py` | Delete dict and warning code |
| `param_schema` alias in `registry.py` | Remove, keep only `parameters` |
| `cli/migrate.py` | Delete or repurpose for future migrations |
| Old strategy names in config validation | Remove from Literal union |

### Future policy

Once HeldToSpec has external users:
1. Follow semver strictly
2. Deprecation warnings for 1 minor version before removal
3. Migration guide in release notes
4. `heldtospec migrate` command for automated config updates

## Consequences

### Positive
- Cleaner, smaller codebase
- Single way to do things (reduced confusion)
- Faster iteration on API design
- Less test code to maintain

### Negative
- Author must update all personal projects using old API
- No migration path if others have adopted early

### Mitigations
- Update all internal projects in a single batch
- Document the single supported replacement without ambiguity
