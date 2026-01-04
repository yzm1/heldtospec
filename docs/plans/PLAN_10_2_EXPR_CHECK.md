# Plan: Phase 10.2 - Inline Polars Expressions (`expr:`)

## Context
Users often need to perform custom checks that are easily expressible in SQL or Polars expressions but don't warrant writing a full custom metric class.
We want to support a generic `expr_check` metric that takes a Polars expression string.

## Goals
1.  Implement `expr_check` metric in `src/metrics/validity_checks.py`.
2.  Support two modes:
    *   **Boolean Mode**: Expression returns a boolean series. Metric passes if all values are True. Returns failure count/percentage otherwise.
    *   **Scalar Mode**: Expression returns a single scalar value (e.g., `col('a').mean()`). Metric returns that value.
3.  Add `expr:` shorthand in `AnalysisTask` config to make this easy to use.

## Design

### 1. Metric Implementation (`src/metrics/validity_checks.py`)

```python
@register(name="expr_check")
def expr_check(df: pl.LazyFrame, expression: str, mode: str = "auto") -> MetricResult:
    """
    Evaluates a Polars SQL expression.
    
    Args:
        expression: The Polars SQL expression string (e.g., "col('a') > 0").
        mode: "auto", "boolean", or "scalar".
              - "boolean": Expects boolean series. Returns pass/fail stats.
              - "scalar": Expects single value. Returns that value.
              - "auto": Tries to infer.
    """
    # Implementation details...
    # Use pl.sql_expr(expression) to parse.
```

### 2. Config Shorthand (`src/quivra/config/models.py`)

We want to allow:

```yaml
analysis_tasks:
  - name: check_positive
    dataset: my_data
    scope: table
    # Shorthand for default_metrics: [{name: expr_check, parameters: {expression: "..."}}]
    expr: "col('value') > 0" 
```

Or maybe `checks` list (Phase 10.4) will handle this better?
For now, adding `expr:` as a top-level field in `AnalysisTask` that appends to `default_metrics` seems like a good bridge.

### 3. Security
Polars SQL expressions are generally safer than `eval()`, but we should still document the risks. `pl.sql_expr` parses the string into an expression object.

## Tasks

- [ ] 10.2.1: Implement `expr_check` metric.
- [ ] 10.2.2: Support boolean logic.
- [ ] 10.2.3: Support scalar logic.
- [ ] 10.2.4: Update `AnalysisTask` model to support `expr:` field.
- [ ] 10.2.5: Documentation & Security.
- [ ] 10.2.6: Tests.
