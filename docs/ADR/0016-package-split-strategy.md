# 16. Package split strategy

Date: 2026-01-04

## Status

Accepted (amended 2026-08-24)

## Context

HeldToSpec's core should remain lightweight with minimal dependencies (Polars, Pydantic, PyYAML). However, advanced use cases require heavy dependencies:

- **ML metrics**: scikit-learn, scipy for drift detection, distribution comparison
- **LLM metrics**: openai, anthropic, sentence-transformers for semantic validation
- **Stats metrics**: scipy, statsmodels for hypothesis testing, outlier detection

Bundling all dependencies makes installation slow and bloated for users who only need basic validation.

## Decision

Split HeldToSpec into multiple packages:

| Package | Dependencies | Purpose |
|---------|--------------|---------|
| `heldtospec` (core) | Polars (with PyArrow), NumPy, Pydantic, PyYAML, and small runtime utilities | Validation engine and built-in metrics; format/service dependencies are extras |
| `heldtospec-ml` | HeldToSpec, scikit-learn, Polars | ML and feature metrics |
| `heldtospec-llm` | HeldToSpec and Polars; provider/embedding dependencies are extras | LLM and semantic metrics |
| `heldtospec-stats` | HeldToSpec, SciPy, NumPy, Polars | Advanced statistical metrics |

Note (0.4.0): beyond the three named in the Context, the core also depends on
NumPy, PyArrow, Rich, questionary, requests, fsspec and a few smaller libraries.
`[project].dependencies` in `pyproject.toml` is the authoritative list.
Only the core package is on PyPI; the three extension packages install from a
source checkout.

Maintainers did not create the originally proposed Airflow, Dagster, and
Prefect distributions. Orchestrators use the public Python API directly, as recorded in
[ADR-0019](0019-orchestrator-integration.md).

### Package structure

```
heldtospec/                    # Monorepo root
├── src/heldtospec/            # Core package
├── packages/
│   ├── heldtospec-ml/
│   ├── heldtospec-llm/
│   └── heldtospec-stats/
```

### Installation

```bash
# Basic usage
python -m pip install heldtospec

# With every core connector and optional service integration
python -m pip install "heldtospec[all]"

# Extension packages: not on PyPI, install from a source checkout
python -m pip install ./packages/heldtospec-ml
python -m pip install "./packages/heldtospec-llm[all]"
python -m pip install ./packages/heldtospec-stats
```

`heldtospec[all]` covers optional features implemented by the core distribution;
it does not install the three separate metric distributions.

### Plugin discovery

Extension packages register their metrics via entry points (see ADR-0015). When `heldtospec-ml` is installed, its metrics automatically appear in the registry.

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
- Provide helpful error messages: "metric 'distribution_drift' requires heldtospec-ml"
- Monorepo tooling (e.g., hatch workspaces) simplifies releases

## References

- ADR-0015: Plugin Architecture
- [Current plugin guide](../plugins.md)
