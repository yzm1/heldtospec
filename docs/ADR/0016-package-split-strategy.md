# 16. Package Split Strategy

Date: 2026-01-04

## Status

Accepted

## Context

Quivra's core should remain lightweight with minimal dependencies (Polars, Pydantic, PyYAML). However, advanced use cases require heavy dependencies:

- **ML metrics**: scikit-learn, scipy for drift detection, distribution comparison
- **LLM metrics**: openai, anthropic, sentence-transformers for semantic validation
- **Stats metrics**: scipy, statsmodels for hypothesis testing, outlier detection

Bundling all dependencies makes installation slow and bloated for users who only need basic validation.

## Decision

Split Quivra into multiple packages:

| Package | Dependencies | Purpose |
|---------|--------------|---------|
| `quivra` (core) | polars, pydantic, pyyaml | Basic validation, all built-in metrics |
| `quivra-ml` | quivra, scikit-learn, scipy | ML/feature store metrics |
| `quivra-llm` | quivra, openai/anthropic (optional) | LLM/semantic metrics |
| `quivra-stats` | quivra, scipy, statsmodels | Advanced statistical tests |
| `quivra-airflow` | quivra, apache-airflow | Airflow operator |
| `quivra-dagster` | quivra, dagster | Dagster integration |
| `quivra-prefect` | quivra, prefect | Prefect integration |

### Package Structure

```
quivra/                    # Monorepo root
├── src/quivra/            # Core package
├── packages/
│   ├── quivra-ml/
│   ├── quivra-llm/
│   ├── quivra-stats/
│   ├── quivra-airflow/
│   ├── quivra-dagster/
│   └── quivra-prefect/
```

### Installation

```bash
# Basic usage
pip install quivra

# With ML metrics
pip install quivra quivra-ml

# Full stack
pip install quivra[all]  # Meta-package with all optional deps
```

### Plugin Discovery

Extension packages register their metrics via entry points (see ADR-0015). When `quivra-ml` is installed, its metrics automatically appear in the registry.

## Consequences

### Positive
- Core remains fast to install (~3 deps)
- Users only pay for what they use
- Clear separation of concerns
- Each package can have its own release cycle

### Negative
- More packages to maintain and version
- Users must know which package has which metrics
- CI matrix expands (test core, test with each optional package)

### Mitigations
- Document which metrics are in which package
- Provide helpful error messages: "metric 'distribution_drift' requires quivra-ml"
- Monorepo tooling (e.g., hatch workspaces) simplifies releases

## References

- Task Tracker Phase 12: Package Splits
- ADR-0015: Plugin Architecture
