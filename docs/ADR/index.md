# Architecture decision records (ADRs)

This directory contains Architecture Decision Records documenting significant technical decisions made during HeldToSpec's development.

## What are ADRs?

ADRs are short documents that capture important architectural decisions along with their context and consequences. They help future maintainers understand why certain design choices were made.

## Index

### Core architecture

- [ADR-0001: Use Polars](0001-use-polars.md) - Why Polars over Pandas/Spark
- [ADR-0002: YAML Configuration](0002-yaml-configuration.md) - Declarative config design
- [ADR-0004: Native Parquet Support](0004-native-parquet-support.md) - First-class Parquet integration
- [ADR-0005: Remote URL Support](0005-remote-url-support.md) - HTTP/S3/GCS data sources
- [ADR-0008: Strategy Simplification](0008-strategy-simplification.md) - Scope strategy refactoring
- [ADR-0006: Environment Variable Substitution](0006-environment-variable-substitution.md) - `${VAR}` expansion in configs
- [ADR-0023: DSL v2 Redesign](0023-dsl-v2.md) - Abandoned alternative configuration syntax
- [ADR-0029: Rename View Strategies to Scope](0029-rename-view-strategies-to-scope.md) - Renumbered from a duplicate 0001
- [Unify Configuration Vocabulary](config-vocabulary.md) - One name per concept across config, CLI and docs

### Plugin system

- [ADR-0012: Enhanced Metric Registration](0012-enhanced-metric-registration.md) - Decorator-based metrics
- [ADR-0013: Parameterized Metrics](0013-parameterized-metrics.md) - Dynamic metric parameters
- [ADR-0015: Plugin Architecture](0015-plugin-architecture.md) - Entry-point discovery model
- [ADR-0016: Package Split Strategy](0016-package-split-strategy.md) - Which metrics ship separately
- [ADR-0020: Output Target Plugin System](0020-output-target-plugins.md) - Pluggable result destinations

### Data sources

- [ADR-0014: Native Database Support](0014-native-database-support.md) - ConnectorX integration
- [ADR-0027: DuckDB Integration](0027-duckdb-integration.md) - In-process SQL analytics
- [ADR-0024: File Format Support Strategy](0024-file-formats.md) - Which formats are first-class

### Validation features

- [ADR-0007: Metric Result Wrapper](0007-metric-result-wrapper.md) - Standardized result format
- [ADR-0009: Unified Column Filtering](0009-unified-column-filtering.md) - Consistent column selection
- [ADR-0025: Document Validation](0025-document-validation.md) - JSON/XML record validation
- [ADR-0018: Schema Inference](0018-schema-inference.md) - Generating a config from data
- [ADR-0021: Expr Check Design](0021-expr-check-design.md) - SQL-expression checks

### Infrastructure

- [ADR-0010: CLI Structure](0010-cli-structure.md) - Command-line interface design
- [ADR-0026: Parallel Execution](0026-parallel-execution.md) - Concurrency model
- [ADR-0019: Orchestrator Integration](0019-orchestrator-integration.md) - Airflow, Dagster and Prefect
- [ADR-0022: dbt Integration Strategy](0022-dbt-integration.md) - Exporting to dbt schema.yml
- [ADR-0028: Metric Computation Batching](0028-metric-batching.md) - Sharing scans across metrics

### Testing

- [ADR-0030: Property-Based Testing Strategy](0030-property-testing.md) - Hypothesis-based testing guidance
- [ADR-0031: Best-in-Class Quality Architecture](0031-best-in-class-quality-architecture.md) - Runtime result boundary and release gates

### Project management

- [ADR-0011: Project Non-Goals](0011-project-non-goals.md) - Superseded early scope decision
- [ADR-0032: Current Project Scope](0032-current-project-scope.md) - Current product boundaries and non-goals
- [ADR-0003: Defer Interactive Builder](0003-defer-interactive-builder.md) - Why the wizard waited
- [ADR-0017: Backward Compatibility Policy](0017-backward-compatibility-policy.md) - What may change and when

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

## See also

- [Development Guide](../DEVELOPMENT.md) - Contributing to HeldToSpec
