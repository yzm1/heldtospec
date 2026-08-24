# Evaluator Internals

The evaluator applies registered metrics to the slices produced by a scope.
Most callers should use `quivra.validate`; these functions are documented for
scope, metric, and engine contributors.

## Task evaluation

::: quivra.evaluator
    options:
      show_source: false
      members:
        - yield_analysis_task_results
        - run_analysis_task

## Threshold evaluation

::: quivra.validation.thresholds
    options:
      show_source: false
      members:
        - ThresholdViolation
        - check_thresholds
        - apply_validators

## Pipeline executor

::: quivra.pipeline_executor.PipelineExecutor
    options:
      show_source: false

## See also

- [Core API](core.md)
- [Metrics API](metrics.md)
- [Custom Scopes](../CUSTOM_SCOPES.md)
