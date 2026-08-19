# Deprecation Audit Report

**Created**: 2026-01-20  
**Task**: 24.1.1 - Audit codebase for all deprecation warnings and deprecated features  
**Author**: A4

## Executive Summary

This document catalogs all deprecated features, legacy code, and backward-compatibility shims found in the quivra codebase. This audit informs tasks 24.1.2 through 24.1.13 for removing deprecated code before the v0.4.0 release.

---

## 1. Deprecated Module Shims

### 1.1 Profile Renderer Shim
- **Location**: `src/quivra/profile/renderer.py`
- **Status**: DEPRECATED (warns on import)
- **Removal Target**: v1.0
- **Migration Path**: Use `quivra.cli.profile_renderer` instead
- **Dependencies**: None external - purely internal refactoring
- **Action Required**: Remove file in v0.4.0 or update warning to v0.4.0

### 1.2 Diff Renderer Shim
- **Location**: `src/quivra/diff/renderer.py`
- **Status**: DEPRECATED (warns on import)
- **Removal Target**: v1.0
- **Migration Path**: Use `quivra.cli.diff_renderer` instead
- **Dependencies**: None external
- **Action Required**: Remove file in v0.4.0 or update warning to v0.4.0

---

## 2. Deprecated Scope/View Strategy Names

### 2.1 Old Strategy Names in Config Model
- **Location**: `src/quivra/config/models.py:263-273`
- **Deprecated Names**:
  - `column_global` → Use `each_column`
  - `grouped_column_iterative` → Use `per_group`
  - `slice_column_iterative` → Use `column_range`
  - `slice_aggregate` → Use `table`
  - `predictor_target_correlation` → Use `correlation`
  - `columns` (alias) → Use `each_column`
  - `grouped` (alias) → Use `per_group`
  - `aggregate` (alias) → Use `table`
- **Action Required**: Remove these from the Literal type in v0.4.0

### 2.2 Scope Aliases in Registry
- **Location**: `src/quivra/scopes/strategies/registry.py:20-31`
- **Contains**: `_ALIASES` dict for backward compatibility
- **Action Required**: Decide whether to keep aliases or remove in v0.4.0

---

## 3. Legacy Metric Functions

### 3.1 Referential Integrity Legacy
- **Location**: `src/metrics/cross_table/integrity.py:144`
- **Function**: `referential_integrity_legacy()`
- **Reason**: Older implementation preserved for compatibility
- **Action Required**: Audit usage and remove if not needed

### 3.2 MetricResult.from_legacy()
- **Location**: `src/quivra/metric_result.py:88`
- **Purpose**: Converts old metric return formats to new MetricResult type
- **Usage**: Called in `src/quivra/execution/runner.py` (lines 99, 114, 146)
- **Action Required**: This is internal machinery - keep for now but document

---

## 4. Backward Compatibility Code

### 4.1 Validation Alias "view" → "scope"
- **Location**: `src/quivra/config/models.py:275`
- **Code**: `validation_alias=AliasChoices("scope", "view")`
- **Purpose**: Accepts both `scope:` and `view:` in config YAML
- **Action Required**: Consider removing "view" alias in v0.4.0

### 4.2 Validation Alias "strategy_options" → "scope_options"
- **Location**: `src/quivra/config/models.py:280`
- **Code**: `validation_alias=AliasChoices("scope_options", "strategy_options")`
- **Action Required**: Consider removing "strategy_options" alias in v0.4.0

### 4.3 Registry Backward Compatibility
- **Location**: `src/quivra/registry.py:181, 200, 432`
- **Purpose**: Supports old decorator signatures without parameters
- **Action Required**: Document that parameterless @register is still supported

### 4.4 Validators Backward Compatibility
- **Location**: `src/quivra/validation/builtin_validators.py:301`
- **Purpose**: ThresholdRule configs compatibility
- **Action Required**: Audit if still needed

---

## 5. Re-export Modules for Compatibility

### 5.1 validity_checks.py Re-export
- **Location**: `src/metrics/validity_checks.py:2`
- **Comment**: "Re-exporting from the new package structure for backward compatibility"
- **Action Required**: Audit import paths across codebase

---

## 6. Stable API Module

### 6.1 Deprecation Framework
- **Location**: `src/quivra/stable.py:258-263`
- **Status**: Placeholder for future deprecated APIs
- **Contains**: Template for @deprecated decorator
- **Action Required**: None - this is infrastructure

---

## 7. Config v0.1 → v0.2 Migration

### 7.1 GX Migration Generator
- **Location**: `src/quivra/migrate/gx/generator.py`
- **Generates**: `str(CURRENT_CONFIG_VERSION)` in migrated configs
- **Action Required**: None. This item said "update to v0.3 or v0.4
  format"; those versions do not exist. `CURRENT_CONFIG_VERSION` is
  `v0.2`, `ConfigMigrator().target_version` is `v0.2`, and
  `detect_version()` on a generated config returns `v0.2` needing no
  migration - acting on this as written would have broken a working
  generator. The literal is now derived from the constant instead of
  duplicated, so the question cannot arise again (Finding 269).

---

## Summary Statistics

| Category | Count | Priority |
|----------|-------|----------|
| Deprecated module shims | 2 | Low (remove in v0.4.0) |
| Deprecated scope names | 8 | Medium (config breaking change) |
| Legacy metric functions | 1 | Low (internal use) |
| Backward compat aliases | 4 | Medium (config convenience) |
| Re-export modules | 1 | Low (import paths) |

---

## Recommended Removal Order

### v0.4.0 Breaking Changes (to remove):
1. **Module shims** - `profile/renderer.py`, `diff/renderer.py`
2. **Old scope names** - Remove from Literal type, keep aliases in registry
3. **Old config aliases** - Remove `view:` alias, keep `scope:` only

### v0.4.0 Keep (backward compat):
1. **MetricResult.from_legacy()** - Still used internally
2. **Registry backward compat** - Supports old @register patterns
3. **Scope aliases in registry** - Still useful shortcuts

### v1.0.0 Full Removal:
1. All remaining legacy code
2. All backward compatibility shims
3. All deprecated aliases

---

## Next Steps

1. Create BREAKING_CHANGES.md documenting all removals (Task 24.1.9)
2. Update migration guide (Task 24.1.12)
3. Remove deprecated modules (Tasks 24.1.2 - 24.1.7)
4. Update error messages (Task 24.1.8)
