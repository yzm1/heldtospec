# Core API Reference

Use the top-level `lydite` package for application code. It exposes the
configuration model, validation functions, result type, and public exception
hierarchy.

## Validation API

::: lydite.api
    options:
      show_source: false
      members:
        - ValidationResult
        - validate
        - validate_config

## Usage

```python
from pathlib import Path

import lydite

result = lydite.validate(Path("config.yaml"))

if result.passed:
    print(f"{len(result.results)} metric results passed")
else:
    for violation in result.violations:
        print(f"{violation['metric']}[{violation['column']}] was {violation['value']}")
```

`ValidationResult.results` is the raw Polars DataFrame; `records` is the
ordered, normalized, JSON-safe record view. Threshold violations are returned
in `violations`, while task and external-effect state is available through
`task_outcomes` and `action_outcomes`. The versioned `to_dict()` and
`to_json()` envelope is the supported serialization boundary for outputs and
orchestrators. The object's `validation_exit_code` and the serialized
envelope's `validation_status` preserve the data-quality decision when a failed
required result action changes the overall `exit_code` and `status`.
Successful runtime results also expose `metadata["plan_id"]`, a deterministic
fingerprint of the resolved config, source schemas, implementation identities,
and execution resource policy. Lydite builds and verifies this immutable plan
before starting runtime hooks or computing metrics.
Configuration and execution failures can raise a `LyditeError` subclass.

## Pipeline executor

`PipelineExecutor` is the lower-level engine used by the API and CLI:

::: lydite.pipeline_executor.PipelineExecutor
    options:
      show_source: true
      show_root_heading: true

Prefer `lydite.validate` unless a framework integration needs direct control
over the executor.

## Errors and exit codes

::: lydite.errors
    options:
      show_source: false
      members:
        - ExitCode
        - LyditeError
        - ConfigError
        - DataIngestError
        - MetricError

## See also

- [Library Usage](../LIBRARY_USAGE.md)
- [Configuration API](config.md)
- [Evaluator Internals](evaluator.md)
