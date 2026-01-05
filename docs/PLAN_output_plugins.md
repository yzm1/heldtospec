# Plan: Extensible Output Plugins

## Goal
Enable users to define custom output destinations for validation results (e.g., Slack, Webhook, Database, Custom File Formats) without modifying the core `quivra` codebase.

## Architecture

The system will use a registry pattern similar to `MetricRegistry` and `ViewStrategyRegistry`.

### 1. Base Interface (`OutputTarget`)

We will define a protocol or abstract base class `OutputTarget` that all output plugins must implement.

```python
from typing import Protocol, Any, Dict
from quivra.evaluator import ValidationResults

class OutputTarget(Protocol):
    """Protocol for output plugins."""

    def write(self, results: ValidationResults, config: Dict[str, Any]) -> None:
        """
        Write validation results to the target.

        Args:
            results: The validation results object containing metrics and metadata.
            config: Configuration dictionary specific to this output target (from YAML).
        """
        ...
```

### 2. Registry (`OutputRegistry`)

A central registry will store available output plugins.

```python
class OutputRegistry:
    _registry = {}

    @classmethod
    def register(cls, name: str, target_cls: Type[OutputTarget]):
        cls._registry[name] = target_cls

    @classmethod
    def get(cls, name: str) -> Type[OutputTarget]:
        return cls._registry[name]
```

### 3. Decorator (`@register_output`)

A decorator to easily register plugins.

```python
def register_output(name: str):
    def decorator(cls):
        OutputRegistry.register(name, cls)
        return cls
    return decorator
```

### 4. Configuration

The YAML configuration will need a section to specify outputs.

```yaml
outputs:
  - type: json
    path: ./results.json
  - type: csv
    path: ./results.csv
  - type: slack  # Custom plugin
    webhook_url: ${SLACK_WEBHOOK_URL}
    channel: "#data-quality"
```

### 5. Integration

The `Evaluator` or the CLI entry point will iterate over the configured outputs and invoke them.

```python
# In CLI or Evaluator
for output_config in config.outputs:
    output_type = output_config.pop("type")
    plugin_cls = OutputRegistry.get(output_type)
    plugin = plugin_cls()
    plugin.write(results, output_config)
```

## Implementation Steps

1.  Define `OutputTarget` protocol in `src/quivra/output/base.py`.
2.  Implement `OutputRegistry` and `@register_output` in `src/quivra/output/registry.py`.
3.  Refactor existing outputs (currently likely in CLI or ad-hoc) into plugins in `src/quivra/output/plugins/`.
    *   `JsonOutput`
    *   `CsvOutput`
    *   `ParquetOutput`
    *   `StdoutOutput`
4.  Update `quivra` CLI/Evaluator to use the registry.

## Future Work

*   Async support for network-based outputs.
*   Filtering results per output (e.g., only send failures to Slack).
