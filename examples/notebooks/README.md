# Jupyter Notebook Integration Example

This example demonstrates how HeldToSpec integrates with Jupyter notebooks using rich HTML representations.

## Installation

```bash
pip install -e ../..
pip install jupyter
```

## Usage

When you run HeldToSpec validations in a Jupyter notebook, the results will automatically display with rich HTML formatting:

```python
import heldtospec
import polars as pl

# Run validation
result = heldtospec.validate("config.yaml")

# Display automatically renders HTML in Jupyter
result  # Shows formatted table with status badge, metrics, violations
```

## Features

### ValidationResult Display

The `ValidationResult` object displays with:
- **Status Badge**: Green for passed, red for failed
- **Summary Statistics**: Total results, exit code, violation count
- **Violations Table**: Expandable table with metric, column, value, and threshold details
- **Results Preview**: First 5 rows of the results DataFrame

### TaskResult Display

Individual task results show:
- Task name with status badge
- Record count, violation count, duration
- Expandable violations list

### RunResult Display

Pipeline run results display:
- Overall status and statistics (tasks, metrics, violations, duration)
- Global errors (if any)
- Expandable task results list

## Example Output

### Successful Validation

When all checks pass, you'll see:

```
HeldToSpec Validation Result ✓ PASSED
Total Results: 10 metrics evaluated
Exit Code: 0
[View Results Preview]
```

### Failed Validation with Violations

When checks fail, you'll see:

```
HeldToSpec Validation Result ✗ FAILED
Total Results: 10 metrics evaluated
Exit Code: 3
Violations: 2

[View Violations]
┌─────────────┬────────┬────────┬───────────┐
│ Metric      │ Column │ Value  │ Threshold │
├─────────────┼────────┼────────┼───────────┤
│ row_count   │ —      │ 500    │ min 1000  │
│ null_pct    │ age    │ 0.25   │ max 0.1   │
└─────────────┴────────┴────────┴───────────┘
```

## Programmatic Access

You can still access the underlying data:

```python
# Check if validation passed
if result.passed:
    print("All checks passed!")
else:
    print(f"Found {len(result.violations)} violations")

# Access the results DataFrame
results_df = result.results
print(results_df)

# Get violation details
for v in result.violations:
    print(
        f"{v['metric']}: {v['value']} violated {v['threshold_type']} {v['threshold']}"
    )
```

## Benefits

1. **Interactive Exploration**: Expand/collapse sections to focus on what matters
2. **Visual Status**: Color-coded badges make it easy to see pass/fail at a glance
3. **Contextual Details**: All relevant information in one place
4. **Data Frame Preview**: Quick view of results without leaving the notebook
5. **Copy-Paste Friendly**: HTML can be saved as notebook output

## See Also

- [Getting Started Guide](../../docs/GETTING_STARTED.md)
- [Library Usage](../../docs/LIBRARY_USAGE.md)
- [Metrics Reference](../../docs/METRICS.md)
