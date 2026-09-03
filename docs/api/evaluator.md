# Evaluator internals

The evaluator applies registered metrics to the slices produced by a scope.
Most callers should use `heldtospec.validate`; these functions are documented for
scope, metric, and engine contributors.

## Task evaluation

::: heldtospec.evaluator
    options:
      show_source: false
      members:
        - yield_analysis_task_results
        - run_analysis_task

## Threshold evaluation

::: heldtospec.validation.thresholds
    options:
      show_source: false
      members:
        - ThresholdViolation
        - check_thresholds
        - apply_validators

## Pipeline executor

::: heldtospec.pipeline_executor.PipelineExecutor
    options:
      show_source: false

## See also

- [Core API](core.md)
- [Metrics API](metrics.md)
- [Custom Scopes](../CUSTOM_SCOPES.md)
