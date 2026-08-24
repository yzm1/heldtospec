# ADR 0025: Document Validation for Non-Tabular Data

**Status**: Accepted  
**Date**: 2026-01-10  
**Deciders**: A2, A3  
**Technical Story**: Support validation of configuration files (JSON, YAML, TOML) that don't represent tabular data

## Context

Quivra was designed primarily for tabular data quality validation (CSV, Parquet, databases). However, users increasingly need to validate configuration files, API responses, and other semi-structured documents. These files may not be naturally tabular but still require schema validation, completeness checks, and structural integrity tests.

Examples include:
- Validating API configuration files (JSON/YAML)
- Checking deployment manifests (Kubernetes YAML)
- Validating application settings (TOML)
- Testing API response structures

## Decision

We will implement a dual-mode validation system:

### 1. Tabular Mode (Default)
- Treats data as rows/columns (existing behavior)
- Uses Polars for efficient processing
- Applies metrics designed for tabular data

### 2. Document Mode (New)
- Treats data as hierarchical documents
- Uses native Python structures (dict/list)
- Applies schema validation and structural checks

### Implementation Details

**Config Model Extension**:
```python
class DocumentCheck(BaseModel):
    """Check for non-tabular document validation"""

    path: str  # JSONPath/XPath expression
    type: str  # Expected type: "string", "number", "array", "object"
    required: bool = True
    pattern: str | None = None  # Regex for string values
    min_value: float | None = None
    max_value: float | None = None
    allowed_values: list[str] | None = None


class DocumentValidation(BaseModel):
    """Document-level validation config"""

    schema_version: str | None = None
    checks: list[DocumentCheck] = []
    allow_additional_properties: bool = True
```

**Data Source Type**:
- New optional field: `format: "document"` in source config
- Automatically inferred for YAML/JSON/TOML if no tabular structure detected
- Falls back to tabular mode if `data_path` is provided

**Validation Approach**:
1. Load document using appropriate parser (PyYAML, JSON stdlib, tomllib)
2. Apply schema checks defined in `document_checks`
3. Support JSONPath-style selectors for nested validation
4. Report violations in standard Quivra format

### File Format Support

Documents validated by this mechanism:
- JSON (`.json`)
- YAML (`.yaml`, `.yml`)
- TOML (`.toml`)

For XML, continue using the XML loader which already handles non-tabular data.

## Consequences

### Positive
- Enables Quivra to validate configuration files and API responses
- Leverages existing Polars infrastructure where possible
- Maintains backward compatibility (tabular mode remains default)
- Consistent error reporting across tabular and document modes

### Negative
- Adds complexity to config model
- Document mode can't leverage Polars optimizations
- May confuse users about when to use which mode
- Requires additional test coverage

### Neutral
- Increases Quivra's scope beyond pure data quality
- Positions Quivra as a general validation framework
- May overlap with tools like JSON Schema validators

## Alternatives Considered

### 1. External JSON Schema Validator Integration
**Pros**: Mature ecosystem, well-defined standards  
**Cons**: Adds external dependency, different config syntax, not unified with Quivra metrics

**Decision**: Rejected - We want unified validation experience

### 2. Convert Documents to Tabular Format
**Pros**: Reuses existing metrics  
**Cons**: Awkward for nested structures, loses semantic meaning

**Decision**: Rejected - Forces unnatural data model

### 3. Separate quivra-document Package
**Pros**: Clear separation of concerns  
**Cons**: Fragments ecosystem, duplicate infrastructure

**Decision**: Rejected - Feature fits core use case

## Related ADRs
- [0002: YAML Configuration](0002-yaml-configuration.md) - Config format
- [0009: Unified Column Filtering](0009-unified-column-filtering.md) - Selection patterns
- [0018: Schema Inference](0018-schema-inference.md) - Type detection

## Implementation Status
- [x] Config models extended (`ConfigMetadata`, `DocumentCheck`, `DocumentValidation`)
- [ ] Document validation engine
- [ ] JSONPath selector support
- [ ] Integration tests
- [ ] Documentation in CONFIG_REFERENCE.md

## Notes
This ADR documents the architectural decision. Actual implementation is tracked in the task tracker under Phase 13.7 (Document Validation).

The document validation system is designed to complement, not replace, tabular validation. Users can mix both modes in a single config by using different sources.
