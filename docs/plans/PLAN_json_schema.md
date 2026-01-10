# Planning Document: JSON Schema for YAML Config IntelliSense (Task 19.13.1)

**Task**: Create JSON Schema for YAML config IntelliSense  
**Owner**: A3  
**Date**: 2026-01-10  
**Complexity**: Medium  
**Priority**: Should

---

## Objective

Create a JSON Schema definition for Quivra's YAML configuration files to enable IDE IntelliSense, autocomplete, validation, and documentation tooltips in VS Code and other editors that support YAML + JSON Schema.

## Benefits

1. **IntelliSense**: Autocomplete for keys, values, and structure
2. **Validation**: Real-time error detection in YAML files
3. **Documentation**: Inline tooltips with field descriptions
4. **Discoverability**: Easier for new users to explore options
5. **Type Safety**: Prevent common configuration errors

## Target Files

- Configuration schema: `docs/quivra-config-schema.json` or `.vscode/quivra-config-schema.json`
- VS Code settings: `.vscode/settings.json` (associate schema with `*.yaml` files)

## Schema Structure

Based on Quivra's configuration model (from `src/quivra/config/models.py`):

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "https://quivra.io/schemas/config-v0.2.json",
  "title": "Quivra Configuration",
  "description": "Configuration schema for Quivra data quality validation",
  "type": "object",
  "required": ["version", "sources", "validate"],
  "properties": {
    "version": {
      "type": "string",
      "enum": ["v0.1", "v0.2"],
      "default": "v0.2",
      "description": "Configuration version"
    },
    "sources": {
      "type": "array",
      "description": "Data source definitions",
      "items": { "$ref": "#/definitions/SourceConfig" }
    },
    "validate": {
      "type": "array",
      "description": "Analysis tasks to execute",
      "items": { "$ref": "#/definitions/AnalysisTask" }
    },
    "degradation": {
      "$ref": "#/definitions/DegradationConfig",
      "description": "Partial failure handling"
    },
    "metadata": {
      "type": "object",
      "description": "Custom metadata (key-value pairs)",
      "additionalProperties": true
    }
  },
  "definitions": {
    "SourceConfig": { ... },
    "FileConfig": { ... },
    "AnalysisTask": { ... },
    "CheckConfig": { ... },
    "ThresholdConfig": { ... },
    ...
  }
}
```

## Key Schema Definitions

### SourceConfig

```json
{
  "type": "object",
  "required": ["name", "files"],
  "properties": {
    "name": {
      "type": "string",
      "description": "Unique dataset name"
    },
    "files": {
      "type": "array",
      "items": { "$ref": "#/definitions/FileConfig" }
    },
    "connection_uri": {
      "type": "string",
      "description": "Database connection URI (for database sources)"
    },
    "query": {
      "type": "string",
      "description": "SQL query (for database sources)"
    }
  }
}
```

### AnalysisTask

```json
{
  "type": "object",
  "required": ["name", "dataset", "scope", "checks"],
  "properties": {
    "name": {
      "type": "string",
      "description": "Task identifier"
    },
    "dataset": {
      "type": "string",
      "description": "Source dataset name"
    },
    "scope": {
      "type": "string",
      "enum": ["column", "table", "group", "partition", "cross", "row"],
      "description": "Validation scope"
    },
    "strategy_options": {
      "type": "object",
      "description": "Scope-specific parameters"
    },
    "checks": {
      "type": "array",
      "items": { "type": "string" },
      "description": "Metrics to run"
    },
    "thresholds": {
      "type": "object",
      "description": "Pass/fail criteria"
    }
  }
}
```

## Implementation Steps

1. **Extract Pydantic Models**
   - Review `src/quivra/config/models.py`
   - Map Pydantic types to JSON Schema types
   - Handle Optional, Union, Literal types

2. **Create JSON Schema File**
   - Location: `docs/quivra-config-schema.json`
   - Include all required/optional fields
   - Add descriptions for each field
   - Define enums for restricted values (scopes, file formats, etc.)

3. **VS Code Integration**
   - Create/update `.vscode/settings.json`
   - Associate schema with YAML files matching pattern

4. **Testing**
   - Open example YAML files in VS Code
   - Verify autocomplete works
   - Test validation (introduce errors, check red squiggles)
   - Test tooltip documentation

5. **Documentation**
   - Add note to README about IDE support
   - Document schema location in CONFIG_REFERENCE.md

## VS Code Settings Configuration

`.vscode/settings.json`:

```json
{
  "yaml.schemas": {
    "./docs/quivra-config-schema.json": [
      "examples/**/*.yaml",
      "**/quivra*.yaml",
      "**/config.yaml"
    ]
  },
  "yaml.validate": true,
  "yaml.completion": true,
  "yaml.hover": true
}
```

## Pydantic to JSON Schema Mapping

| Pydantic Type | JSON Schema Type | Notes |
|--------------|------------------|-------|
| `str` | `"string"` | |
| `int` | `"integer"` | |
| `float` | `"number"` | |
| `bool` | `"boolean"` | |
| `list[T]` | `"array"`, `items: T` | |
| `dict` | `"object"` | |
| `Optional[T]` | `T` (not required) | |
| `Literal["a", "b"]` | `enum: ["a", "b"]` | |
| `Union[A, B]` | `oneOf: [A, B]` | |

## Scope Enums

From existing codebase:

```json
{
  "scope": {
    "enum": ["column", "table", "group", "partition", "cross", "row", "document"],
    "description": "Validation scope:\n- column: Single column analysis\n- table: Entire table\n- group: Grouped aggregations\n- partition: Partitioned data\n- cross: Cross-table joins\n- row: Row-level validation\n- document: JSON/XML documents"
  }
}
```

## File Format Enums

```json
{
  "format": {
    "enum": ["csv", "tsv", "parquet", "json", "jsonl", "excel", "xml", "delta", "iceberg"],
    "description": "File format"
  }
}
```

## Example Usage

After implementation, users can:

1. **Autocomplete**:
   ```yaml
   validate:
     - name: check_completeness
       scope: [Ctrl+Space shows: column, table, group, ...]
   ```

2. **Validation**:
   ```yaml
   validate:
     - scope: invalid_scope  # Red squiggle: "Value must be one of: column, table, ..."
   ```

3. **Tooltips**:
   Hovering over `scope` shows: "Validation scope: column, table, group, ..."

## Risks & Mitigations

1. **Risk**: Schema becomes out of sync with code
   - **Mitigation**: Add comment in models.py to update schema when changing config structure
   - **Future**: Generate schema from Pydantic models automatically

2. **Risk**: Schema is too strict, blocks valid configs
   - **Mitigation**: Use `additionalProperties: true` where flexibility is needed

3. **Risk**: Large schema file is hard to maintain
   - **Mitigation**: Well-organized with `definitions`, comments

## Acceptance Criteria

- [ ] `quivra-config-schema.json` created in `docs/`
- [ ] `.vscode/settings.json` configured with schema association
- [ ] All top-level config keys defined (version, sources, validate, degradation, metadata)
- [ ] All SourceConfig, FileConfig, AnalysisTask fields defined
- [ ] Enums for scope, format, degradation mode
- [ ] Descriptions for all fields (visible in tooltips)
- [ ] Tested in VS Code with example configs (autocomplete, validation, tooltips work)
- [ ] README updated with IDE support note
- [ ] Task 19.13.1 marked completed

## Timeline

- Planning: 15 minutes (complete)
- Schema creation: 40 minutes
- VS Code integration: 10 minutes
- Testing: 15 minutes
- Documentation: 10 minutes
- **Total**: ~90 minutes

---

**Status**: Planning complete, ready for implementation.
