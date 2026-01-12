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

## Built-in Slack Plugin

Quivra includes a built-in Slack webhook output plugin for sending validation results to Slack channels.

### Setup

1. **Create a Slack App**: Visit [https://api.slack.com/apps](https://api.slack.com/apps) and create a new app
2. **Enable Incoming Webhooks**: Navigate to "Incoming Webhooks" in your app settings and activate it
3. **Create Webhook URL**: Add a new webhook to your desired channel (e.g., #data-quality)
4. **Save Webhook URL**: Store the URL securely (recommended: use environment variable)

### Basic Usage

```yaml
outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
```

**Note**: Always use environment variables for webhook URLs to avoid committing secrets to version control.

### Configuration Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `webhook_url` | string | **required** | Slack incoming webhook URL (supports env vars like `${VAR}`) |
| `channel` | string | webhook default | Override webhook's default channel (e.g., `#data-quality`) |
| `username` | string | `"Quivra"` | Custom bot name to display in Slack |
| `icon_emoji` | string | none | Bot icon emoji (e.g., `:chart_with_upwards_trend:`) |
| `notify_on_success` | boolean | `true` | Send notification when validation passes |
| `notify_on_failure` | boolean | `true` | Send notification when validation fails |
| `mention_on_failure` | string | none | Mention user/group on failure (e.g., `@data-team`) |
| `include_summary` | boolean | `true` | Include metrics summary in message |
| `include_violations` | boolean | `true` | Include violation details in message |
| `max_violations` | integer | `10` | Maximum number of violations to show in detail |
| `timeout` | integer | `30` | HTTP request timeout in seconds |

### Advanced Configuration

```yaml
outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    
    # Channel and bot customization
    channel: "#data-quality-alerts"
    username: "Data Quality Monitor"
    icon_emoji: ":chart_with_upwards_trend:"
    
    # Notification behavior
    notify_on_success: false   # Only alert on failures
    notify_on_failure: true    # Always alert on failures
    mention_on_failure: "@data-team"  # Tag team on failures
    
    # Content customization
    include_summary: true
    include_violations: true
    max_violations: 5          # Limit to first 5 violations
    
    # Network configuration
    timeout: 30                # 30 second timeout
```

### Message Format

#### Success Message
```
✅ Data Quality Check Passed

Source: orders_validation.yaml
Results: 15 metrics evaluated
Status: All checks passed
Time: 2024-01-10 15:30:45 UTC
```

#### Failure Message
```
❌ Data Quality Check Failed

Source: orders_validation.yaml
Results: 15 metrics evaluated
Violations: 3 thresholds breached
Status: ⚠️ Action required

Violations:
• completeness (orders.customer_id): 0.85 < 0.95 (min)
• uniqueness (orders.order_id): 0.98 < 1.0 (min)
• row_count (orders): 450 < 500 (min)

@data-team please investigate
```

### Use Cases

#### 1. Alert on Failures Only

```yaml
outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    notify_on_success: false  # Reduce noise
    notify_on_failure: true
    mention_on_failure: "@data-team"
```

#### 2. Different Channels for Success/Failure

```yaml
outputs:
  # Success notifications
  - type: slack
    webhook_url: "${SLACK_SUCCESS_WEBHOOK}"
    notify_on_success: true
    notify_on_failure: false
  
  # Failure alerts
  - type: slack
    webhook_url: "${SLACK_ALERT_WEBHOOK}"
    notify_on_success: false
    notify_on_failure: true
    mention_on_failure: "@oncall"
```

#### 3. Combined with Other Outputs

```yaml
outputs:
  # Alert team on Slack
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    notify_on_success: false
  
  # Archive all results
  - type: json
    path: "results/validation_${timestamp}.json"
  
  # CI/CD integration
  - type: junit
    path: "results/junit.xml"
```

### Security Best Practices

1. **Never commit webhook URLs**: Always use environment variables
2. **Use restricted webhooks**: Create separate webhooks for different purposes
3. **Limit permissions**: Slack incoming webhooks can only post to specific channels
4. **Rotate regularly**: Regenerate webhook URLs periodically
5. **Monitor usage**: Track webhook usage in Slack app analytics

### Troubleshooting

#### "Failed to send Slack notification"
- **Check webhook URL**: Verify the URL is correct and starts with `https://hooks.slack.com/`
- **Check network**: Ensure the system running Quivra can reach hooks.slack.com
- **Check Slack app**: Verify the app is still installed and webhook is active

#### Messages not appearing in Slack
- **Check channel**: Verify the webhook is configured for the correct channel
- **Check app permissions**: Ensure the Slack app has permission to post
- **Check workspace**: Confirm you're looking at the right Slack workspace

#### Webhook URL environment variable not found
- **Set the variable**: `export SLACK_WEBHOOK_URL="https://hooks.slack.com/..."`
- **Check variable name**: Ensure the name in YAML matches the environment
- **Check quoting**: In YAML, use `"${VAR}"` not `$VAR`

### Rate Limits

Slack incoming webhooks have generous rate limits:
- **1 request per second** per webhook URL
- Quivra sends **1 message per validation run**
- For high-frequency validations, consider batching or using different webhooks

### See Also

- [Slack Incoming Webhooks Documentation](https://api.slack.com/messaging/webhooks)
- [Slack Block Kit](https://api.slack.com/block-kit) - Message formatting
- [Example Configuration](../examples/ex_slack_output.yaml)
- [Custom Output Plugins](#creating-a-plugin) - Building your own plugins

## Built-in Plugins

Quivra comes with several built-in output plugins:

### S3 Output

Writes validation results directly to an S3 bucket.

**Requirements:**
```bash
pip install quivra[s3]
```

**Configuration:**
```yaml
outputs:
  - type: s3
    path: "s3://my-bucket/quality/results.json"  # Must start with s3://
    format: "json"                               # json (default) or csv
    compression: "gzip"                          # gzip or none (default)
    aws_profile: "my-profile"                    # Optional AWS profile
    endpoint_url: "https://minio.local"          # Optional custom endpoint
```

### JSON Output
Writes results as a JSON file or prints to stdout.

```yaml
outputs:
  - type: json
    path: "results.json"
    indent: 2
```

### CSV Output
Writes results as a CSV file.

```yaml
outputs:
  - type: csv
    path: "results.csv"
```
