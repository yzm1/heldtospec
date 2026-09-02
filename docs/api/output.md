# Output API Reference

Output targets receive a `ValidationResult` plus target-specific configuration.
Use `ValidationResult.to_dict()` or `to_json()` when forwarding the complete
result so downstream systems receive the versioned public envelope.

## Protocol and registry

::: heldtospec.output.base.OutputTarget
    options:
      show_source: false

::: heldtospec.output.registry
    options:
      show_source: false
      members:
        - register_output
        - OutputRegistry

## Built-in targets

The built-in configured-output names are `stdout`, `json`, `csv`, `parquet`,
`junit`, `webhook`, `slack`, `teams`, `email`, `prometheus`, and `s3`. Each
target's options are listed in [Custom Outputs](../CUSTOM_OUTPUTS.md).

## Minimal custom target

```python
from pathlib import Path
from typing import Any

from heldtospec import ValidationResult
from heldtospec.output import register_output


@register_output("example_audit")
class AuditOutput:
    def write(
        self,
        result: ValidationResult,
        config: dict[str, Any],
    ) -> None:
        destination = Path(config["destination"])
        destination.write_text(
            result.to_json(),
            encoding="utf-8",
        )
```

External packages publish the class through the `heldtospec.outputs` entry-point
group.

## See also

- [Custom Outputs](../CUSTOM_OUTPUTS.md)
- [Plugin System](../plugins.md)
