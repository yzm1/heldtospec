# 16. Package Split Strategy

Date: 2026-01-04

## Status

Accepted (amended 2026-08-24)

## Context

Lydite's core should remain lightweight with minimal dependencies (Polars, Pydantic, PyYAML). However, advanced use cases require heavy dependencies:

- **ML metrics**: scikit-learn, scipy for drift detection, distribution comparison
- **LLM metrics**: openai, anthropic, sentence-transformers for semantic validation
- **Stats metrics**: scipy, statsmodels for hypothesis testing, outlier detection

Bundling all dependencies makes installation slow and bloated for users who only need basic validation.

## Decision

Split Lydite into multiple packages:

| Package | Dependencies | Purpose |
|---------|--------------|---------|
| `lydite` (core) | Polars, Pydantic, PyYAML, and small runtime utilities | Validation engine and built-in metrics; format/service dependencies are extras |
| `lydite-ml` | Lydite, scikit-learn, Polars | ML and feature metrics |
| `lydite-llm` | Lydite and Polars; provider/embedding dependencies are extras | LLM and semantic metrics |
| `lydite-stats` | Lydite, SciPy, NumPy, Polars | Advanced statistical metrics |

The originally proposed Airflow, Dagster, and Prefect distributions were not
created. Orchestrators use the public Python API directly, as recorded in
[ADR-0019](0019-orchestrator-integration.md).

### Package Structure

```
lydite/                    # Monorepo root
├── src/lydite/            # Core package
├── packages/
│   ├── lydite-ml/
│   ├── lydite-llm/
│   └── lydite-stats/
```

### Installation

```bash
# Basic usage
pip install lydite

# With every core connector and optional service integration
pip install 'lydite[all]'

# Repository extension packages during development
pip install -e packages/lydite-ml
pip install -e 'packages/lydite-llm[all]'
pip install -e packages/lydite-stats
```

`lydite[all]` covers optional features implemented by the core distribution;
it does not install the three separate metric distributions.

### Plugin Discovery

Extension packages register their metrics via entry points (see ADR-0015). When `lydite-ml` is installed, its metrics automatically appear in the registry.

## Consequences

### Positive
- Specialized ML, LLM, and statistics stacks stay out of the core install
- Users only pay for what they use
- Clear separation of concerns
- Each package can have its own release cycle

### Negative
- More packages to maintain and version
- Users must know which package has which metrics
- CI matrix expands (test core, test with each optional package)

### Mitigations
- Document which metrics are in which package
- Provide helpful error messages: "metric 'distribution_drift' requires lydite-ml"
- Monorepo tooling (e.g., hatch workspaces) simplifies releases

## References

- Task Tracker Phase 12: Package Splits
- ADR-0015: Plugin Architecture
- [Current plugin guide](../plugins.md)
