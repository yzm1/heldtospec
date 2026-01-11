# Plan: Great Expectations Migration (Task 16.8)

**Status**: Planning
**Priority**: Should
**Task ID**: 16.8
**Author**: A2
**Created**: 2024-10-24

## 1. Overview

Many users potentially migrating to Quivra already have a significant investment in Great Expectations (GX). To ease this transition, we need a set of tools that can parse existing GX "Expectation Suites" (JSON files) and automatically convert them into Quivra YAML configuration files.

## 2. Problem Statement

Manually rewriting hundreds of validation rules from GX's proprietary JSON format to Quivra's YAML format is error-prone and time-consuming. Users need a "one-click" migration path to try Quivra without losing their existing definitions.

## 3. Proposed Solution

We will build a sub-package `quivra.migrate.gx` that provides:
1.  A parser for GX JSON Expectation Suites.
2.  A mapping layer that translates GX "Expectation Types" to Quivra "Metrics".
3.  A CLI command `quivra migrate gx <suite.json> --output <quivra.yaml>`.

## 4. Architecture

### 4.1. Directory Structure

```
src/quivra/migrate/
├── __init__.py
├── base.py                 # Abstract base class for migrations
└── gx/
    ├── __init__.py
    ├── parser.py           # Handles loading and parsing GX JSON
    ├── mappings.py         # Dictionary mapping GX expectations -> Quivra checks
    └── convert.py          # Main logic to orchestrate conversion
```

### 4.2. Command Line Interface

```bash
quivra migrate gx my_suite.json --output quivra_config.yaml
```

To support this, we will add a new `quivra migrate` command group to the main CLI.

## 5. Mapping Strategy

We need to map specific GX expectations to Quivra equivalents.

**Simple Direct Mappings:**

| GX Expectation | Quivra Check | Notes |
| :--- | :--- | :--- |
| `expect_column_values_to_not_be_null` | `completeness` (metric: `null_count` == 0) | |
| `expect_column_values_to_be_unique` | `uniqueness` (metric: `unique_count` == rows) | |
| `expect_column_values_to_be_between` | `range` | Map `min_value` -> `min`, `max_value` -> `max` |
| `expect_column_values_to_be_in_set` | `allowed_values` | |

**Complex Mappings:**

Some expectations might require converting to "Expression Checks" if a direct metric doesn't exist, or generating warnings if they are not supported.

### 4.3. Handling Unsupported Expectations

The converter should not fail on unsupported expectations. instead, it should:
1.  Log a warning to the console.
2.  Include a comment in the generated YAML: `# TODO: Manual migration needed for: expect_column_kl_divergence...`

## 6. Implementation Steps

### Phase 1: Foundation (Task 16.8.2)
- Create `src/quivra/migrate/base.py`.
- Create `src/quivra/migrate/gx/parser.py`.
- Define the `GXSuite` dataclass to hold parsed info.

### Phase 2: Mappings (Task 16.8.4)
- Create `src/quivra/migrate/gx/mappings.py`.
- Implement `map_expectation(gx_config: dict) -> QuivraTask | None`.
- Cover top 10 most common GX expectations.

### Phase 3: Converter Logic & CLI (Task 16.8.3)
- Implement `convert_suite_to_config` in `src/quivra/migrate/gx/convert.py`.
- Add `quivra migrate` command in `src/quivra/cli`.

## 7. Success Criteria

- Successfully converts a sample GX suite containing null checks, range checks, and set checks.
- Generates valid Quivra YAML that runs with `quivra validate`.
- 90% unit test coverage for the mapping logic.

## 8. Risks & Mitigation

- **Risk**: GX API changes frequently.
- **Mitigation**: We parse the *serialized JSON*, which is more stable than their Internal Python API. We will target the V3 suite format.
