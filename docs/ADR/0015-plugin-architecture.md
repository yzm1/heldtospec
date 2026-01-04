# 15. Plugin Architecture

Date: 2026-01-04

## Status

Accepted

## Context

Quivra needs extensibility across multiple dimensions:
- **Metrics**: Custom validation logic
- **Loaders**: Custom file formats and data sources
- **Outputs**: Custom result destinations (webhooks, observability platforms)
- **Scopes**: Custom data slicing strategies
- **Validators**: Custom pass/fail conditions
- **Config Providers**: Custom secrets/variable resolution

A consistent, discoverable pattern is needed to avoid fragmented extension mechanisms.

## Decision

Adopt a unified plugin architecture based on:

1. **Decorator-based registration**: `@register_metric`, `@register_loader`, `@register_output`, etc.
2. **Protocol/ABC base classes**: Each plugin type has a defined interface
3. **Entry point discovery**: Plugins can be installed as separate packages and auto-discovered via `pyproject.toml` entry points
4. **Lazy loading**: Plugins are loaded on first use, not at import time

### Pattern

```python
# Plugin definition (in user code or separate package)
from quivra import register_metric

@register_metric(category="custom", description="My metric")
def my_metric(df: pl.LazyFrame) -> MetricResult:
    ...

# Entry point registration (pyproject.toml)
[project.entry-points."quivra.metrics"]
my_metric = "my_package:my_metric"
```

### Plugin Types and Entry Point Groups

| Plugin Type | Decorator | Entry Point Group | Base Class |
|-------------|-----------|-------------------|------------|
| Metrics | `@register_metric` | `quivra.metrics` | `Callable` |
| Loaders | `@register_loader` | `quivra.loaders` | `LoaderFn` |
| Outputs | `@register_output` | `quivra.outputs` | `OutputTarget` |
| Scopes | `@register_scope` | `quivra.scopes` | `ViewStrategy` |
| Validators | `@register_validator` | `quivra.validators` | `Validator` |
| Providers | `@register_provider` | `quivra.providers` | `ConfigProvider` |

## Consequences

### Positive
- Consistent mental model for all extensions
- Third-party packages can extend Quivra without modifying core
- Lazy loading keeps startup fast
- Entry points enable pip-installable plugins

### Negative
- More abstractions to maintain
- Entry point discovery adds slight overhead
- Users must learn the pattern (mitigated by good docs and examples)

## References

- Task Tracker Phase 11: Extensibility & Integration
- Python entry points: https://packaging.python.org/en/latest/specifications/entry-points/
