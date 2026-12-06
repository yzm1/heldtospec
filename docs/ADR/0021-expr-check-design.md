# 21. Expr check design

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

Note (0.4.0): the shipped `expr_check` does not evaluate Python-syntax Polars
expressions. It parses the string with Polars' SQL expression parser,
`pl.sql_expr`, so expressions are written as SQL (`price > 0 AND price < 10000`),
not as `pl.col(...)` calls. The examples below show the implemented syntax; the
original proposal evaluated Python expression strings with a restricted
`eval`; nobody built that version.

### Syntax

```yaml
validate:
  - name: price_sanity
    dataset: orders
    scope: table
    expr: price > 0 AND price < 10000

  - name: total_calculation
    dataset: orders
    scope: each_row
    expr: quantity * unit_price = total

  - name: status_consistency
    dataset: users
    scope: table
    expr: status = 'active' OR end_date IS NOT NULL
```

### Implementation

The `expr:` field is syntactic sugar for a parameterized `expr_check` metric:

```python
# In config/models.py (already implemented)
if self.expr:
    metric = ParameterizedMetric(
        name="expr_check", parameters={"expression": self.expr}
    )
    self.default_metrics.append(metric)
```

### Expression evaluation

`expr_check` lives in `src/heldtospec/metrics/validity/constraints.py` and is
registered with `@register`. In outline:

```python
@register(category=MetricCategory.VALIDITY, input_mode=MetricInputMode.SLICE)
def expr_check(df: pl.LazyFrame, expression: str, mode: str = "auto") -> MetricResult:
    try:
        expr = pl.sql_expr(expression)
    except Exception as e:
        return MetricResult(value=None, error=f"Invalid expression syntax: {e}")
    # mode="boolean": value is the percentage of rows where the expression
    # is True, with passed/total/null_count in `details`.
    # mode="scalar": value is the single value the expression computes.
    # mode="auto": boolean for a boolean column, scalar for an aggregate.
    ...
```

The metric does not return a pass/fail flag. Its `value` is checked against
thresholds like any other metric; in boolean mode,
`thresholds: {expr_check: {min: 100}}` requires every row to pass.

### Security

Expressions go through Polars' SQL expression parser rather than Python
evaluation. That does not make a configuration safe to run untrusted: a
configuration can still read sources, load plugins and write outputs. See
[Security](../SECURITY.md) for the trust model.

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
- `heldtospec -c config.yaml --validate` to test expressions

## References

- Polars expression API: https://pola.rs/docs/python/
