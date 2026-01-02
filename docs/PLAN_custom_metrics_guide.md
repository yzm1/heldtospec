# Planning Document: Custom Metrics Implementation Guide (Task 5.1.5)

**Task ID:** 5.1.5  
**Objective:** Create `docs/CUSTOM_METRICS.md` with comprehensive guide for implementing custom metrics  
**Context:** Phase 3 completed parameter injection; registry supports param_schema; users need guide for extending Quivra  
**Dependencies:** Task 3.3.12 (completed), Task 5.1.4 (METRICS.md - completed)

---

## 1. Problem Analysis

### Current State
- **Registry System:** Decorator-based `@register` in `src/quivra/registry.py`
  - Supports class-based and function-based metrics
  - Accepts `param_schema` for parameterized metrics
  - Metadata: `description`, `param_schema`, `requires_capabilities`

- **Metric Loading:** `src/quivra/metric_loader.py` discovers metrics from:
  - Built-in modules (`src/metrics/`)
  - Custom paths via `QUIVRA_METRIC_PATH` environment variable
  
- **Parameter Injection:** `src/quivra/evaluator.py` handles:
  - Parsing `MetricSpec` (string or `ParameterizedMetric`)
  - Injecting parameters via `**kwargs`
  - Backward-compatible fallback for non-parameterized calls

### Gap
- No developer documentation for creating custom metrics
- Users don't know how to:
  - Register metrics with `@register`
  - Define `param_schema` for parameterized metrics
  - Structure custom metric modules
  - Test custom metrics
  - Load custom metrics via `QUIVRA_METRIC_PATH`

---

## 2. Design Decisions

### Documentation Structure
```markdown
# Custom Metrics Development Guide

## Overview
- Why create custom metrics
- Architecture: registry, loader, evaluator
- Two patterns: class-based and function-based

## Quick Start
- Minimal example (5-line metric)
- Registration
- Testing
- Usage in YAML

## Step-by-Step Tutorial
### 1. Simple Metric (non-parameterized)
### 2. Parameterized Metric
### 3. Multi-return Metrics (dict)
### 4. Metrics with Capabilities

## Best Practices
- Lazy evaluation patterns
- Error handling
- Logging
- Type hints
- Docstrings

## Advanced Topics
- Custom view strategies
- Cross-column metrics
- Temporal metrics
- Integration testing

## Reference
- Registry API
- param_schema format
- Capabilities system
- Environment variables
```

### Code Examples Strategy
- **Progression:** Simple → Parameterized → Advanced
- **Self-contained:** Each example is runnable
- **Documented:** Inline comments explain design choices
- **Realistic:** Use cases from actual domains (ML, data quality, etc.)

### Example Domains
1. **Data Quality:** Custom null detection with thresholds
2. **Business Logic:** Revenue validation, SLA checks
3. **ML Metrics:** Custom confusion matrix, AUC calculation
4. **Temporal:** Trend detection, seasonality checks

---

## 3. Implementation Plan

### Phase 1: Overview and Quick Start
1. Explain metric lifecycle: registration → loading → execution
2. Minimal working example (5 lines):
   ```python
   @register
   def row_density(df: pl.LazyFrame) -> float:
       return df.collect().height / df.width
   ```
3. Show YAML usage

### Phase 2: Core Patterns
1. **Class-based Metrics:**
   - Structure with `name` attribute
   - `__call__` method signature
   - When to use (state, complex logic)

2. **Function-based Metrics:**
   - Direct decoration
   - When to use (simple, pure functions)
   - Name inference from function name

### Phase 3: Parameterized Metrics
1. Define `param_schema`:
   ```python
   @register(
       description="Check values in custom range",
       param_schema={
           "min": {"type": float, "required": True, "description": "Min value"},
           "max": {"type": float, "required": True, "description": "Max value"}
       }
   )
   def custom_range(df: pl.LazyFrame, min: float, max: float) -> float:
       # Implementation
   ```

2. Parameter validation patterns
3. YAML configuration examples
4. Multiple parameter calls

### Phase 4: Advanced Features
1. **Multi-return Metrics (dict):**
   - Return dictionaries for complex results
   - Threshold checking on dict keys

2. **Capabilities:**
   - Define `requires_capabilities` for view strategy constraints
   - Example: metrics needing grouped or ordered data

3. **Error Handling:**
   - Use `logger` for warnings
   - Return `None` for inapplicable cases
   - Raise `MetricError` for configuration errors

### Phase 5: Testing and Deployment
1. Unit testing patterns:
   - Fixtures for sample data
   - Test edge cases (empty, nulls, wrong types)
   - Parameter validation tests

2. Module organization:
   - File structure for custom metric packages
   - `__init__.py` imports
   - Multiple metrics per module

3. Loading custom metrics:
   - `QUIVRA_METRIC_PATH` environment variable
   - Directory structure conventions
   - Debugging import issues

### Phase 6: Real-world Examples
1. **Example 1:** Revenue validation metric
   ```python
   @register(param_schema={"min_revenue": {"type": float, "required": True}})
   def revenue_threshold_check(df: pl.LazyFrame, min_revenue: float) -> float:
       """Check % of transactions above minimum revenue."""
   ```

2. **Example 2:** ML confusion matrix
   ```python
   @register
   def confusion_matrix(df: pl.LazyFrame) -> dict:
       """Compute TP, TN, FP, FN from predictions and labels."""
   ```

3. **Example 3:** Temporal trend detection
   ```python
   @register
   class TrendDetector:
       requires_capabilities = {ViewCapability.ACCEPTS_DATASOURCE_ORDERING}
   ```

---

## 4. Testing Strategy

### Verification Steps
1. **Code Examples:** All code snippets must be syntactically valid
2. **End-to-End Test:** Create a test custom metric and load it
3. **Cross-references:** Ensure links to METRICS.md and registry code work
4. **Completeness:** Cover all registry features (class, function, param_schema, capabilities)

### Manual Review
- Test example metrics can be registered
- Verify YAML configs are valid
- Check that param_schema examples match actual format
- Confirm environment variable instructions work

---

## 5. Success Criteria

1. ✅ Quick start example in < 10 lines
2. ✅ Complete tutorial covering all registration patterns
3. ✅ 3+ real-world example metrics
4. ✅ param_schema documentation with all options
5. ✅ Testing section with pytest examples
6. ✅ Deployment section with QUIVRA_METRIC_PATH
7. ✅ Cross-references to METRICS.md and codebase

---

## 6. Open Questions

1. **Include API Reference?**
   - Decision: Yes, include registry decorator signature and param_schema format

2. **Show Performance Tips?**
   - Decision: Yes, section on lazy evaluation and avoiding unnecessary collects

3. **Document Metric Discovery Algorithm?**
   - Decision: Brief explanation, refer to metric_loader.py for details

---

## 7. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Examples become outdated | Medium | Medium | Keep examples simple, avoid fragile dependencies |
| Users confused by param_schema format | Low | High | Provide multiple complete examples |
| Custom metrics break on Quivra updates | Low | Medium | Document version compatibility, recommend testing |

---

## Next Steps
1. Create `docs/CUSTOM_METRICS.md` with full structure
2. Write quick start and core patterns sections
3. Add 3+ complete example metrics
4. Document testing and deployment workflows
5. Cross-reference with METRICS.md
