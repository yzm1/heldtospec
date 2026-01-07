# Documentation Audit Tracker

This document tracks the consistency, completeness, and quality of user-facing documentation.

## Audit Date: 2026-01-07

---

## 1. Terminology Consistency

### Current Vocabulary (v0.2+)
| Old Term | New Term | Status |
|----------|----------|--------|
| `data_sources` | `sources` | ✅ Alias supported, docs updated |
| `analysis_tasks` | `validate` | ✅ Alias supported, docs updated |
| `default_metrics` | `checks` | ✅ Alias supported, docs updated |
| `view` | `scope` | ⚠️ Mixed usage in some docs/tests |
| `view_strategy` | `scope` | ⚠️ Found in ROADMAP_v1.md, PLAN.md |
| `ViewStrategy` | `Scope` | ⚠️ Found in PLAN_output_plugins.md (Skipped - file missing) |

### Files Requiring Terminology Updates
| File | Issue | Priority |
|------|-------|----------|
| `docs/ROADMAP_v1.md` | Contains `view:`, `view_strategy`, `ViewStrategy`, old `analysis_tasks` references | Low (historical doc) |
| `docs/PLAN.md` | Contains "Views Refinement" section | Low (planning doc) |
| `docs/PLAN_output_plugins.md` | References `ViewStrategyRegistry` | Medium |
| `docs/PLUGINS.md` | Uses `data_sources:` in examples | Medium |
| Various test files | Use `view:` in YAML strings | Low (backward compat) |

---

## 2. Documentation Inventory

### Core User-Facing Docs

| File | Purpose | Status | Issues |
|------|---------|--------|--------|
| `GETTING_STARTED.md` | Installation & quick start | ✅ Good | Uses modern `sources`/`validate` terminology |
| `CONFIG_REFERENCE.md` | Full YAML schema reference | ✅ Good | Well-structured, uses new terminology |
| `CONFIG_REFERENCE_V2.md` | Future DSL draft | ✅ OK | Clearly marked as draft/experimental. Keep separate from main reference. |
| `CUSTOM_METRICS.md` | Metric development guide | ✅ Good | Comprehensive, 1200+ lines |
| `CUSTOM_OUTPUTS.md` | Output plugin development | ✅ Good | New in v0.2 |
| `CUSTOM_DATA_SOURCES.md` | Data source plugin development | ✅ Good | New in v0.2 |
| `CLI.md` | CLI command reference | ⚠️ Review | Check completeness |
| `METRICS.md` | Built-in metrics reference | ⚠️ Review | Check if up-to-date |
| `PERFORMANCE.md` | Performance optimization | ⚠️ Review | Check completeness |
| `DEBUGGING.md` | Troubleshooting guide | ⚠️ Review | Check completeness |
| `SECURITY.md` | Security considerations | ✅ Good | Covers key concerns |
| `LIBRARY_USAGE.md` | Python API usage | ⚠️ Review | Check API accuracy |

### Feature-Specific Docs

| File | Purpose | Status | Issues |
|------|---------|--------|--------|
| `CONTRACTS.md` | Data contracts feature | ⚠️ Review | Check if matches implementation |
| `PROFILING.md` | Data profiling feature | ⚠️ Review | Check if matches implementation |
| `DIFF.md` | Data diff feature | ⚠️ Review | Check if matches implementation |
| `LINEAGE.md` | Data lineage feature | ⚠️ Review | Check if matches implementation |
| `ANOMALY_DETECTION.md` | Anomaly detection | ⚠️ Review | Check if matches implementation |
| `PLUGINS.md` | Plugin system overview | ⚠️ Review | Small caps name, Uses old `data_sources` terminology |

### Internal/Planning Docs

| File | Purpose | Status | Issues |
|------|---------|--------|--------|
| `ROADMAP_v1.md` | Historical roadmap | 📁 Archive | Contains outdated terminology (expected) |
| `PLAN.md` | Early design notes | 📁 Archive | Contains outdated terminology (expected) |
| `PLAN_*.md` | Feature planning docs | 📁 Archive | May have outdated info |
| `TASK_TRACKER.md` | Task management | ✅ Active | Keep updated |
| `ADR/*.md` | Architecture decisions | ✅ Active | Historical record, don't update |

---

## 3. Recommendations

### High Priority
1. ~~**Merge or Remove `CONFIG_REFERENCE_V2.md`**~~ - Reviewed: This is a draft for a future DSL format, not a duplicate. Keep separate.
2. **Update `PLUGINS.md`** - ✅ Done: Replaced `data_sources:` with `sources:` in examples
3. **Update `PLAN_output_plugins.md`** - ✅ Done: Replaced `ViewStrategyRegistry` with `ScopeRegistry`

### Medium Priority
4. **Review `CLI.md`** - Ensure all commands are documented with examples
5. **Review `METRICS.md`** - Ensure all 68 built-in metrics are listed with examples, remove non-existing metrics. ensure all built-in metrics follow the same naming convention.
6. **Review `LIBRARY_USAGE.md`** - Ensure Python API examples work - as part of the test suite

### Low Priority (Historical Docs)
7. **Archive `ROADMAP_v1.md`** - Move to `docs/archive/` (already marked as v1)
8. **Archive `PLAN.md`** - Move to `docs/archive/`
9. **Keep test files with `view:`** - Backward compatibility tests are valid

---

## 4. Missing Documentation

| Topic | Priority | Notes |
|-------|----------|-------|
| `ORCHESTRATORS.md` | Medium | Task 11.2.5 - Document Airflow/Dagster/Prefect integration |
| `SCHEMA_INFERENCE.md` | Medium | Task 12.4.12 - Document `quivra infer` command |
| `DBT_INTEGRATION.md` | Low | Task 10.5.10 - Document dbt integration |
| `MIGRATING_FROM_GX.md` | Low | Task 16.8.10 - Migration from Great Expectations |
| `DEPLOYMENT.md` | Medium | Kubernetes, Docker, CI/CD deployment patterns |

---

## 5. Formatting Standards

### Recommended Structure
- **Title**: `# Feature Name`
- **Intro**: 1-2 sentence overview
- **Table of Contents**: For docs > 100 lines
- **Prerequisites**: If applicable
- **Quick Start**: Minimal working example
- **Reference sections**: Detailed documentation
- **Examples**: Real-world use cases
- **See Also**: Links to related docs

### Code Block Standards
- Use ` ```yaml ` for YAML examples
- Use ` ```python ` for Python code
- Use ` ```bash ` for CLI commands
- Include expected output where helpful

---

## 6. Action Items

- [ ] Review CONFIG_REFERENCE_V2.md vs CONFIG_REFERENCE.md
- [ ] Update PLUGINS.md terminology
- [ ] Update PLAN_output_plugins.md terminology
- [ ] Audit CLI.md completeness
- [ ] Audit METRICS.md completeness
- [ ] Audit LIBRARY_USAGE.md accuracy
- [ ] Review feature docs (CONTRACTS, PROFILING, DIFF, LINEAGE, ANOMALY)
- [ ] Add document: scope section to CONFIG_REFERENCE.md (task 10.4.7)
