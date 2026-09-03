# Core API reference

Use the top-level `heldtospec` package for application code. It exposes the
configuration model, validation functions, result type, and public exception
hierarchy.

## Validation API

::: heldtospec.api
    options:
      show_source: false
      members:
        - ValidationResult
        - validate
        - validate_config

## Usage

```python
from pathlib import Path

import heldtospec

result = heldtospec.validate(Path("config.yaml"))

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
and execution resource policy. HeldToSpec builds and verifies this immutable plan
before starting runtime hooks or computing metrics.
Configuration and execution failures can raise a `HeldToSpecError` subclass.

## Pipeline executor

`PipelineExecutor` is the lower-level engine used by the API and CLI:

::: heldtospec.pipeline_executor.PipelineExecutor
    options:
      show_source: true
      show_root_heading: true

Prefer `heldtospec.validate` unless a framework integration needs direct control
over the executor.

## Errors and exit codes

`heldtospec.__all__` exports 37 exception classes. All of them are rendered
below, because a name a caller can `except` is a name they need to be able to
look up. An earlier version of this page listed five by hand, so the other
thirty-two were exported as public API and documented nowhere.

::: heldtospec.errors
    options:
      show_source: false
      filters:
        - "!^_"


## See also

- [Library Usage](../LIBRARY_USAGE.md)
- [Configuration API](config.md)
- [Evaluator Internals](evaluator.md)
