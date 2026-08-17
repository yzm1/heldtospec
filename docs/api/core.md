# Core API Reference

This section documents the core Quivra API for programmatic usage.

## Core Modules

### Pipeline Execution

::: quivra.pipeline_executor.PipelineExecutor
    options:
      show_source: true
      show_root_heading: true

### Configuration Loading

::: quivra.config.loader
    options:
      show_source: false
      members:
        - load_config
        - load_config_from_yaml

### Error Handling

::: quivra.errors
    options:
      show_source: false
      members:
        - QuivraError
        - ConfigError
        - DataIngestError
        - MetricError
        - ThresholdViolation

## Usage Example

```python
from quivra.cli import run_pipeline
from quivra.cli.config_loader import load_configs_from_paths

# Load configuration (a list: later files override earlier ones)
config = load_configs_from_paths(["config.yaml"])

# Run validation
results_df, exit_code, violations = run_pipeline(
    config=config,
    fail_fast=False,
)

# Check results
if exit_code == 0:
    print("All validations passed!")
else:
    print(f"Found {len(violations)} threshold violations")
    for violation in violations:
        print(f"  - {violation.task_name}: {violation.check_name} failed")
```

## See Also

- [Library Usage Guide](../LIBRARY_USAGE.md) - Integration patterns
- [Configuration API](config.md) - Configuration models
- [Evaluator API](evaluator.md) - Validation execution
