# Output API Reference

Output targets receive a `ValidationResult` plus target-specific configuration.

## Protocol and registry

::: quivra.output.base.OutputTarget
    options:
      show_source: false

::: quivra.output.registry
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
import json
from pathlib import Path
from typing import Any

from quivra import ValidationResult
from quivra.output import register_output

@register_output("example_audit")
class AuditOutput:
    def write(
        self,
        result: ValidationResult,
        config: dict[str, Any],
    ) -> None:
        destination = Path(config["destination"])
        destination.write_text(
            json.dumps(
                {
                    "passed": result.passed,
                    "metric_count": len(result.results),
                    "violations": result.violations,
                },
                default=str,
            ),
            encoding="utf-8",
        )
```

External packages publish the class through the `quivra.outputs` entry-point
group.

## See also

- [Custom Outputs](../CUSTOM_OUTPUTS.md)
- [Plugin System](../plugins.md)
