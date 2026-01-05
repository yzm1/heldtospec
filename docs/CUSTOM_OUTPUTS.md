# Custom Output Plugins

Quivra allows you to define custom output destinations for your validation results. This is useful for integrating with external systems like Slack, Databases, Webhooks, or custom file formats.

## How it Works

Quivra uses a registry system to manage output plugins. You can register a new plugin by creating a class that implements the `OutputTarget` protocol and decorating it with `@register_output`.

## Creating a Plugin

### 1. Define the Plugin Class

Your class must implement the `write` method, which takes the validation results and a configuration dictionary.

```python
from typing import Any
from quivra.output import OutputTarget, register_output

@register_output("my_custom_output")
class MyCustomOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Write results to the custom target.
        
        Args:
            result: The ValidationResult object (contains .results DataFrame).
            config: The configuration dictionary from the YAML file.
        """
        # Access the Polars DataFrame
        df = result.results
        
        # Get config parameters
        api_key = config.get("api_key")
        
        # Implement your logic here
        print(f"Writing {len(df)} rows to custom output with key {api_key}")
```

### 2. Registering the Plugin

There are two ways to register your plugin:

#### Method A: Import at Runtime
If you are running Quivra from a Python script, simply import your plugin module before running the validation.

```python
import my_plugin_module  # This triggers the @register_output decorator
import quivra

quivra.validate("config.yaml")
```

#### Method B: Entry Points (Recommended for Libraries)
If you are packaging your plugin as a Python library, you can use `entry_points` in your `pyproject.toml` or `setup.py` to automatically register it.

**pyproject.toml:**
```toml
[project.entry-points."quivra.outputs"]
my_custom_output = "my_package.plugins:MyCustomOutput"
```

## Using the Plugin

Once registered, you can use your plugin in the Quivra YAML configuration file.

```yaml
# config.yaml
outputs:
  - type: my_custom_output
    api_key: "secret-123"
    other_param: "value"
```

## Example: Webhook Plugin

Here is a complete example of a plugin that sends results to a webhook.

```python
import requests
from quivra.output import OutputTarget, register_output

@register_output("webhook")
class WebhookOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        url = config.get("url")
        if not url:
            raise ValueError("Webhook output requires 'url' parameter")
            
        # Convert results to JSON-serializable format
        data = result.results.to_dicts()
        
        response = requests.post(url, json={"results": data})
        response.raise_for_status()
```

**Configuration:**
```yaml
outputs:
  - type: webhook
    url: "https://api.example.com/ingest"
```
