# Architecture Decision Records (ADRs)

This directory contains Architecture Decision Records documenting significant technical decisions made during Lydite's development.

## What are ADRs?

ADRs are short documents that capture important architectural decisions along with their context and consequences. They help future maintainers understand why certain design choices were made.

## Index

### Core Architecture

- [ADR-0001: Use Polars](0001-use-polars.md) - Why Polars over Pandas/Spark
- [ADR-0002: YAML Configuration](0002-yaml-configuration.md) - Declarative config design
- [ADR-0004: Native Parquet Support](0004-native-parquet-support.md) - First-class Parquet integration
- [ADR-0005: Remote URL Support](0005-remote-url-support.md) - HTTP/S3/GCS data sources
- [ADR-0008: Strategy Simplification](0008-strategy-simplification.md) - Scope strategy refactoring

### Plugin System

- [ADR-0012: Enhanced Metric Registration](0012-enhanced-metric-registration.md) - Decorator-based metrics
- [ADR-0013: Parameterized Metrics](0013-parameterized-metrics.md) - Dynamic metric parameters

### Data Sources

- [ADR-0014: Native Database Support](0014-native-database-support.md) - ConnectorX integration
- [ADR-0027: DuckDB Integration](0027-duckdb-integration.md) - In-process SQL analytics

### Validation Features

- [ADR-0007: Metric Result Wrapper](0007-metric-result-wrapper.md) - Standardized result format
- [ADR-0009: Unified Column Filtering](0009-unified-column-filtering.md) - Consistent column selection
- [ADR-0025: Document Validation](0025-document-validation.md) - JSON/XML record validation

### Infrastructure

- [ADR-0010: CLI Structure](0010-cli-structure.md) - Command-line interface design
- [ADR-0026: Parallel Execution](0026-parallel-execution.md) - Concurrency model

### Testing

- [ADR-0030: Property-Based Testing Strategy](0030-property-testing.md) - Hypothesis-based testing guidance
- [ADR-0031: Best-in-Class Quality Architecture](0031-best-in-class-quality-architecture.md) - Runtime result boundary and release gates

### Project Management

- [ADR-0011: Project Non-Goals](0011-project-non-goals.md) - Superseded early scope decision
- [ADR-0032: Current Project Scope](0032-current-project-scope.md) - Current product boundaries and non-goals

## Template

New ADRs should follow the [template](0000-template.md):

```markdown
# [Number]: [Title]

**Status**: [Proposed | Accepted | Deprecated | Superseded by ADR-XXXX]
**Date**: YYYY-MM-DD
**Deciders**: [Names/Roles]

## Context

What is the issue we're addressing?

## Decision

What did we decide to do?

## Consequences

What becomes easier or more difficult?
```

## See Also

- [Development Guide](../DEVELOPMENT.md) - Contributing to Lydite
