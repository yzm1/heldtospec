# Python library usage

The supported Python entry point is `heldtospec.validate`. It loads a YAML config
or accepts an already validated `RootConfig`, executes its analysis tasks, and
returns a `ValidationResult`.

## Run a configuration

```python
from pathlib import Path

import heldtospec

result = heldtospec.validate(Path("heldtospec.yaml"))

print(f"passed={result.passed}")
print(f"metrics={len(result.results)}")
print(f"violations={len(result.violations)}")
print(f"exit_code={result.exit_code}")
```

`config` may be a string path, a `Path`, or a `heldtospec.RootConfig`. Passing an
unsupported type raises `ConfigError`.

## Validate configuration without executing metrics

```python
import heldtospec

if heldtospec.validate_config("heldtospec.yaml"):
    print("Configuration is valid")
```

This uses HeldToSpec's data-free validation mode. It parses and validates the
configuration, loads registered metric packages, and checks that the declared
metrics and scope capabilities are compatible. It does not run metric
evaluation.

The equivalent result-returning call is:

```python
result = heldtospec.validate("heldtospec.yaml", validate_config_only=True)
```

## Construct a config in Python

Use the same keys as the YAML schema:

```python
import heldtospec

config = heldtospec.RootConfig.model_validate(
    {
        "version": "v0.2",
        "sources": [
            {
                "name": "customers",
                "files": [{"alias": "input", "path": "data/customers.csv"}],
            }
        ],
        "validate": [
            {
                "name": "customer_quality",
                "dataset": "customers",
                "scope": "each_column",
                "checks": ["column_null_percentage"],
                "thresholds": {
                    "column_null_percentage": {"max": 5.0},
                },
            }
        ],
    }
)

result = heldtospec.validate(config)
```

See the [Configuration Reference](CONFIG_REFERENCE.md) for the complete model.

## Handle results

`ValidationResult` has these public attributes:

| Attribute | Type | Meaning |
|---|---|---|
| `passed` | `bool` | `True` when the exit code is success. Read-only and derived, so it can never disagree with `exit_code`; construct a failing result by giving it a failing `exit_code`. |
| `status` | `str` | Stable semantic status such as `success`, `violation`, or `data_error` |
| `results` | `polars.DataFrame` | Metric result rows |
| `records` | `list[dict]` | Ordered, normalized metric records from the versioned result schema |
| `violations` | `list[dict]` | Threshold violations |
| `exit_code` | `int` | Overall HeldToSpec exit code, including required-action policy |
| `validation_exit_code` | `int` | Data-quality exit code before result actions |
| `config` | `RootConfig \| None` | Resolved configuration |
| `config_identity` | `str \| None` | SHA-256 identity of the resolved configuration |
| `metadata` | `dict[str, Any]` | Run identity, timing, producer metadata, and deterministic `plan_id`. Carries `sampling` — `{run, sources}`, covering both `--sample` and a per-file `sampling:` block — whenever any subset was examined, and no `sampling` key at all otherwise, so its presence is the signal. |
| `task_outcomes` | `list[dict]` | Ordered terminal outcome for each task |
| `action_outcomes` | `list[dict]` | Outcomes for history, streaming, and output effects |

The serialized envelope includes `schema_version: "2.0"`, `records`,
`validation_status`, and the fields above. It also retains `results` as the
compatibility view of the raw DataFrame rows. The result-schema version is
independent of the HeldToSpec package and YAML configuration versions.

Each violation dictionary contains `metric`, `column`, `value`,
`threshold_type`, `threshold`, and `message`. `message` is the explanation a
pluggable validator wrote and is `None` for an ordinary threshold violation,
where the bound already says what happened. When a validator fails on a
non-numeric value, `threshold_type` is the validator's own name and `threshold`
repeats the value, so `message` is the only field carrying the reason:

```python
for violation in result.violations:
    print(
        f"{violation['metric']}[{violation['column']}] = "
        f"{violation['value']} (required "
        f"{violation['threshold_type']} {violation['threshold']})"
    )
```

Use `to_dict()` or `to_json()` when passing a result to another system:

```python
payload = result.to_dict()
json_text = result.to_json()
```

The Polars DataFrame remains available directly for filtering and export:

```python
import polars as pl

errors = result.results.filter(
    pl.col("value").cast(pl.String).str.starts_with("ERROR:")
)
result.results.write_parquet("quality-results.parquet")
```

## Configured outputs are the CLI's job

`validate()` runs the checks and returns the result. It does **not** execute a
config's `outputs:` block. The same config that writes `results.json` under
`heldtospec -c config.yaml` writes nothing through the library call, and
`action_outcomes` comes back empty:

```text
# given a config declaring: outputs: [{type: json, path: out.json}]
>>> result = heldtospec.validate("config.yaml")
>>> Path("out.json").exists()
False
>>> result.action_outcomes
[]
```

This is deliberate: a library call should not write files or contact a webhook
as a side effect of being asked whether the data is valid. It does mean a config
written for the CLI behaves differently here, with no warning.

To dispatch them yourself, resolve each entry against the output registry:

```python
import heldtospec
from heldtospec.output import output_registry

result = heldtospec.validate("heldtospec.yaml")
if result.config:
    for entry in result.config.outputs:
        output_registry.get(entry["type"])().write(result, entry)
```

`examples/custom_outputs/run_example.py` does exactly this, and is the reason
that example exists.

---

## Error handling

Catch public exceptions from the top-level package:

```python
import heldtospec

try:
    result = heldtospec.validate("heldtospec.yaml")
except heldtospec.ConfigError as exc:
    print(f"Configuration error: {exc}")
except heldtospec.HeldToSpecError as exc:
    print(f"Validation could not run: {exc}")
else:
    if not result.passed:
        print(f"Data failed {len(result.violations)} threshold(s)")
```

The method returns threshold violations as a non-passing result instead of
raising configuration exceptions.

## Stable import surface

Applications that want an explicitly versioned compatibility surface can use:

```python
from heldtospec.stable import STABLE_API_VERSION, validate
```

The stable module currently reports API version `1.0` and re-exports the same
runtime result and exception types as the main package.

## Extending HeldToSpec

The top-level package also exports `register`, `register_scope`, `MetricResult`,
and `ScopeCapability` for extensions. See:

- [Custom Metrics](CUSTOM_METRICS.md)
- [Plugin System](plugins.md)
- [API Versioning](API_VERSIONING.md)
