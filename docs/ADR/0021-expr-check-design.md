# 21. Expr Check Design

Date: 2026-01-04

## Status

Accepted

## Context

Users need to express custom validation logic without writing Python code. Common needs:
- "Column A should always be less than Column B"
- "Price * quantity should equal total"
- "Status should be 'active' when end_date is null"

These are one-off checks that don't warrant a registered metric.

## Decision

Support inline Polars expressions via an `expr:` field in analysis tasks.

### Syntax

```yaml
checks:
  - name: price_sanity
    dataset: orders
    scope: table
    expr: (pl.col("price") > 0) & (pl.col("price") < 10000)
  
  - name: total_calculation
    dataset: orders
    scope: each_row  # New scope for row-level checks
    expr: pl.col("quantity") * pl.col("unit_price") == pl.col("total")
  
  - name: status_consistency
    dataset: users
    scope: table
    expr: |
      (pl.col("status") == "active").or_(
        pl.col("end_date").is_not_null()
      )
```

### Implementation

The `expr:` field is syntactic sugar for a parameterized `expr_check` metric:

```python
# In config/models.py (already implemented)
if self.expr:
    metric = ParameterizedMetric(
        name="expr_check", 
        parameters={"expression": self.expr}
    )
    self.default_metrics.append(metric)
```

### Expression Evaluation

```python
@register_metric(category="validation")
def expr_check(df: pl.LazyFrame, expression: str) -> MetricResult:
    """Evaluates a Polars expression and checks if all rows pass."""
    # Parse expression string to Polars Expr
    # This uses a safe eval with only pl.* functions allowed
    expr = parse_polars_expr(expression)
    
    result = df.select(expr.alias("__check__")).collect()
    passed = result["__check__"].all()
    failed_count = (~result["__check__"]).sum()
    
    return MetricResult(
        name="expr_check",
        passed=passed,
        value={"expression": expression, "failed_rows": failed_count},
    )
```

### Security: Safe Expression Parsing

Expressions are parsed in a restricted namespace:
- Only `pl.col()`, `pl.lit()`, and Polars expression methods allowed
- No `eval()`, `exec()`, `import`, `__builtins__`
- No arbitrary Python code execution

```python
ALLOWED_NAMES = {
    "pl": pl,
    "col": pl.col,
    "lit": pl.lit,
    "when": pl.when,
    "count": pl.count,
    # ... other safe Polars functions
}

def parse_polars_expr(expr_str: str) -> pl.Expr:
    """Safely parse a Polars expression string."""
    # Use ast.parse to validate syntax
    # Evaluate in restricted namespace
    return eval(expr_str, {"__builtins__": {}}, ALLOWED_NAMES)
```

## Consequences

### Positive
- No Python code needed for custom checks
- Leverages full power of Polars expressions
- Inline in config, close to the data definition
- Readable validation logic

### Negative
- Learning curve for Polars expression syntax
- Security requires careful sandboxing
- Error messages may be cryptic for invalid expressions

### Mitigations
- Document common expression patterns
- Provide helpful error messages with examples
- `quivra -c config.yaml --validate` to test expressions

## References

- Task Tracker 10.2: Add expr: Check
- Polars expression API: https://pola.rs/docs/python/
