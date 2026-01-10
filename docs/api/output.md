# Output API Reference

Result formatting and output plugins.

## Output Registry

::: quivra.output.registry
    options:
      show_source: false

## Built-in Outputs

### JUnit XML

::: quivra.output.junit
    options:
      show_source: false

### Output Plugins

::: quivra.output.plugins
    options:
      show_source: false

## Custom Outputs

See [Custom Outputs Guide](../CUSTOM_OUTPUTS.md) for creating custom output plugins.

```python
from quivra.output.registry import register_output_plugin

@register_output_plugin("slack")
class SlackOutputPlugin:
    \"\"\"Send validation results to Slack webhook.\"\"\"
    
    def write(self, df: pl.DataFrame, config: dict) -> None:
        webhook_url = config.get("webhook_url")
        # Send to Slack...
```

## See Also

- [Custom Outputs](../CUSTOM_OUTPUTS.md) - Plugin development guide
- [Plugin System](../PLUGINS.md) - Plugin architecture
