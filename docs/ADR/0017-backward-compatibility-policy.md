# 17. Backward Compatibility Policy

Date: 2026-01-04

## Status

Accepted

## Context

Lydite has accumulated backward compatibility code:
- `src/lydite/view_strategies.py` - deprecated import shim
- `src/lydite/views/legacy.py` - duplicate compat module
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
- Lydite currently has a single user (the author)
- No external users means no breaking change pain
- Clean API is more valuable than migration support
- Simpler codebase enables faster iteration

### Removal Checklist

| Item | Action |
|------|--------|
| `src/lydite/view_strategies.py` | Delete |
| `src/lydite/views/legacy.py` | Delete |
| `DEPRECATED_STRATEGIES` in `views/strategies.py` | Delete dict and warning code |
| `param_schema` alias in `registry.py` | Remove, keep only `parameters` |
| `cli/migrate.py` | Delete or repurpose for future migrations |
| Old strategy names in config validation | Remove from Literal union |

### Future Policy

Once Lydite has external users:
1. Follow semver strictly
2. Deprecation warnings for 1 minor version before removal
3. Migration guide in release notes
4. `lydite migrate` command for automated config updates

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
- Update all internal projects in a single batch (Task 10.6.13)
- Document the "new" (only) way clearly

## References

- Task Tracker 10.6.7-10.6.13
