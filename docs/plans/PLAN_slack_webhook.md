# Plan: Slack Webhook Output Plugin (Task 19.12.1)

**Date:** 2026-01-10
**Owner:** A3
**Complexity:** Medium
**Dependencies:** None

## Objective

Create a production-ready Slack webhook output plugin that sends data quality validation results to Slack channels. The plugin should provide informative, well-formatted messages that enable teams to quickly identify and respond to data quality issues.

## Current State Analysis

### Existing Output Plugin Architecture

1. **Base Protocol** (`src/quivra/output/base.py`):
   ```python
   @runtime_checkable
   class OutputTarget(Protocol):
       def write(self, result: Any, config: dict[str, Any]) -> None:
           ...
   ```

2. **Registry System** (`src/quivra/output/registry.py`):
   - `@register_output(name)` decorator
   - Plugin discovery via entry points
   - `OutputRegistry.register()` and `OutputRegistry.get()`

3. **Existing Plugins** (`src/quivra/output/plugins.py`):
   - `JsonOutput`: Write results to JSON files
   - `CsvOutput`: Write results to CSV files
   - `ParquetOutput`: Write results to Parquet files
   - `StdoutOutput`: Print results to console

4. **ValidationResult Interface** (`src/quivra/api.py`):
   ```python
   @dataclass
   class ValidationResult:
       passed: bool
       results: pl.DataFrame
       violations: list[dict[str, Any]]
       exit_code: int
       config: RootConfig | None
   ```

### Slack Incoming Webhooks

Slack provides [Incoming Webhooks](https://api.slack.com/messaging/webhooks) for posting messages to channels. Key features:

- **Simple HTTP POST**: Send JSON payload to webhook URL
- **Message Formatting**: Support for [Block Kit](https://api.slack.com/block-kit) (rich formatting)
- **No Authentication**: Webhook URL itself is the auth token
- **Rate Limits**: Generally generous for reasonable usage

### Message Format Options

1. **Simple Text**: Basic string message (legacy format)
2. **Block Kit**: Modern, rich formatted messages with sections, fields, buttons, etc.

## Design Decisions

### 1. Message Format

Use **Block Kit** for rich formatting:
- Clear visual hierarchy
- Support for failure/success states with colors
- Ability to show key metrics in structured format
- Links to detailed reports
- Emoji indicators for quick visual scanning

### 2. Configuration Options

```yaml
outputs:
  - type: slack
    webhook_url: "https://hooks.slack.com/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXX"
    # Optional: Environment variable for webhook URL (recommended for security)
    # webhook_url: "${SLACK_WEBHOOK_URL}"
    
    # Message customization
    channel: "#data-quality"  # Optional: Override webhook default channel
    username: "Quivra Bot"    # Optional: Custom bot name (default: "Quivra")
    icon_emoji: ":chart_with_upwards_trend:"  # Optional: Bot icon
    
    # Notification behavior
    notify_on_success: false  # Optional: Only notify on failures (default: true)
    notify_on_failure: true   # Optional: Always notify on failures (default: true)
    mention_on_failure: "@data-team"  # Optional: Mention users/groups on failure
    
    # Content customization
    include_summary: true     # Optional: Include metrics summary (default: true)
    include_violations: true  # Optional: Include violation details (default: true)
    max_violations: 10        # Optional: Limit violation details (default: 10)
    include_link: true        # Optional: Link to detailed report (default: false)
    report_url: "https://my-dashboard.com/reports/${run_id}"  # Optional: Custom URL
```

### 3. Message Structure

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
Time: 2024-01-10 15:30:45 UTC

Violations:
• completeness (orders.customer_id): 0.85 < 0.95 (min)
• uniqueness (orders.order_id): 0.98 < 1.0 (min)
• row_count (orders): 450 < 500 (min)

@data-team please investigate
```

### 4. Error Handling

- **Network Errors**: Log error, don't fail the entire validation
- **Invalid Webhook URL**: Validate format, provide clear error message
- **Rate Limiting**: Respect Slack's rate limits
- **Timeout**: Set reasonable timeout (default 30s)
- **Credentials**: Support environment variable substitution for webhook URL

### 5. Security Considerations

- **Never log webhook URLs**: Mask credentials in logs
- **Environment Variables**: Recommend using `${SLACK_WEBHOOK_URL}` pattern
- **HTTPS Only**: Validate webhook URL uses HTTPS
- **No Data in Messages**: Don't include sensitive data values, only metrics

## Implementation Plan

### Phase 1: Core Plugin Implementation

1. Create `src/quivra/output/slack.py`:
   - `SlackOutput` class implementing `OutputTarget` protocol
   - HTTP client for webhook requests (using `requests` or `httpx`)
   - Message formatting logic (Block Kit)
   - Configuration validation

### Phase 2: Message Formatting

1. Create helper functions for message building:
   - `_build_header_block()`: Title and status emoji
   - `_build_summary_block()`: Metrics summary
   - `_build_violations_block()`: Detailed violations
   - `_build_footer_block()`: Timestamp and links

2. Implement color coding:
   - Green for success
   - Red for failures
   - Yellow for warnings (if applicable)

### Phase 3: Configuration and Registration

1. Register plugin in `src/quivra/output/plugins.py`:
   - Add `@register_output("slack")` decorator
   - Or create separate file and import in `__init__.py`

2. Add dependencies:
   - `requests` or `httpx` for HTTP client
   - Already in dependencies or add as optional

### Phase 4: Testing

1. Create `tests/unit/output/test_slack.py`:
   - Test message formatting
   - Test configuration validation
   - Mock HTTP requests
   - Test error handling

2. Create `tests/integration/output/test_slack_integration.py`:
   - Test against real webhook (optional, can be manual)
   - Or use webhook testing service

### Phase 5: Documentation

1. Update `docs/CUSTOM_OUTPUTS.md`:
   - Add Slack plugin usage example
   - Document configuration options
   - Show message format examples

2. Update `docs/PLUGINS.md`:
   - Mark Slack plugin as available (not "coming soon")

3. Create example config:
   - `examples/ex_slack_output.yaml`

## File List

### New Files

1. `src/quivra/output/slack.py` - Main Slack output plugin (200-300 lines)
2. `tests/unit/output/test_slack.py` - Unit tests (150-200 lines)
3. `examples/ex_slack_output.yaml` - Example configuration (30-50 lines)
4. `docs/plans/PLAN_slack_webhook.md` - This planning document

### Modified Files

1. `src/quivra/output/__init__.py` - Import and expose SlackOutput (if needed)
2. `docs/CUSTOM_OUTPUTS.md` - Add Slack plugin documentation
3. `docs/PLUGINS.md` - Update plugin availability table
4. `docs/TASK_TRACKER.md` - Mark task 19.12.1 as completed

### Dependencies

Check if `requests` is already in dependencies:
- If not, add as optional dependency: `requests>=2.28.0`
- Alternative: Use `urllib` from stdlib (no extra dependency)

## Technical Specifications

### SlackOutput Class Structure

```python
from typing import Any
import logging
from datetime import datetime
import json

from .base import OutputTarget
from .registry import register_output
from ..errors import OutputWriteError

logger = logging.getLogger(__name__)


@register_output("slack")
class SlackOutput(OutputTarget):
    """Send validation results to Slack via webhook."""
    
    def write(self, result: Any, config: dict[str, Any]) -> None:
        """Send results to Slack."""
        # 1. Validate configuration
        webhook_url = self._get_webhook_url(config)
        
        # 2. Check notification conditions
        if not self._should_notify(result, config):
            logger.debug("Skipping Slack notification based on config")
            return
        
        # 3. Build message payload
        payload = self._build_message(result, config)
        
        # 4. Send to Slack
        self._send_webhook(webhook_url, payload)
    
    def _get_webhook_url(self, config: dict[str, Any]) -> str:
        """Extract and validate webhook URL."""
        ...
    
    def _should_notify(self, result: Any, config: dict[str, Any]) -> bool:
        """Determine if notification should be sent."""
        ...
    
    def _build_message(self, result: Any, config: dict[str, Any]) -> dict:
        """Build Slack Block Kit message."""
        ...
    
    def _send_webhook(self, url: str, payload: dict) -> None:
        """Send HTTP POST to webhook URL."""
        ...
```

### Slack Block Kit Message Structure

```python
{
    "blocks": [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": "✅ Data Quality Check Passed"
            }
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": "*Source:*\norders_validation.yaml"},
                {"type": "mrkdwn", "text": "*Results:*\n15 metrics evaluated"},
                {"type": "mrkdwn", "text": "*Status:*\nAll checks passed"},
                {"type": "mrkdwn", "text": "*Time:*\n2024-01-10 15:30:45 UTC"}
            ]
        },
        {
            "type": "divider"
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": "Powered by Quivra • <https://github.com/yzm1/quivra|View on GitHub>"
                }
            ]
        }
    ]
}
```

### HTTP Client Implementation

Use `urllib` from stdlib to avoid extra dependencies:

```python
import urllib.request
import urllib.error
from typing import Any

def _send_webhook(self, url: str, payload: dict) -> None:
    """Send HTTP POST to Slack webhook."""
    try:
        data = json.dumps(payload).encode('utf-8')
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'Quivra/0.3.0'
        }
        
        req = urllib.request.Request(url, data=data, headers=headers, method='POST')
        
        with urllib.request.urlopen(req, timeout=30) as response:
            if response.status == 200:
                logger.info("✓ Slack notification sent successfully")
            else:
                logger.warning(f"Slack webhook returned status {response.status}")
    
    except urllib.error.URLError as e:
        logger.error(f"Failed to send Slack notification: {e}")
        # Don't raise - output failures shouldn't fail validation
    except Exception as e:
        logger.error(f"Unexpected error sending Slack notification: {e}")
```

## Configuration Examples

### Basic Usage

```yaml
sources:
  - name: orders
    path: data/orders.csv
    format: csv

tasks:
  - name: Data Quality Checks
    source: orders
    scope: table
    metrics:
      - name: completeness
        columns: [order_id, customer_id]
        min: 0.95

outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
```

### Advanced Usage

```yaml
outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    channel: "#data-quality-alerts"
    username: "DQ Monitor"
    icon_emoji: ":robot_face:"
    notify_on_success: false
    notify_on_failure: true
    mention_on_failure: "@data-team"
    include_summary: true
    include_violations: true
    max_violations: 5
    report_url: "https://dashboard.example.com/reports/${timestamp}"
```

### Multiple Outputs

```yaml
outputs:
  # Slack for alerts
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    notify_on_success: false
  
  # JSON for archival
  - type: json
    path: "results/validation_${timestamp}.json"
  
  # JUnit for CI integration
  - type: junit
    path: "results/junit.xml"
```

## Testing Strategy

### Unit Tests

1. **Message Formatting Tests**:
   - Test success message format
   - Test failure message format
   - Test violation detail formatting
   - Test message truncation (max_violations)

2. **Configuration Tests**:
   - Test webhook URL validation
   - Test environment variable substitution
   - Test default values
   - Test invalid configurations

3. **Notification Logic Tests**:
   - Test notify_on_success=false skips success
   - Test notify_on_failure=true always notifies
   - Test mention_on_failure adds mentions

4. **Error Handling Tests**:
   - Test network error handling
   - Test invalid URL handling
   - Test timeout handling

### Integration Tests (Manual/Optional)

1. **Real Webhook Test**:
   - Create test Slack workspace
   - Create incoming webhook
   - Send test messages
   - Verify formatting and delivery

2. **CI/CD Test** (if automated):
   - Use webhook testing service (e.g., webhook.site)
   - Capture and validate POST payload

## Common Pitfalls and Solutions

### Pitfall 1: Logging Webhook URLs

```python
# WRONG: Logs sensitive webhook URL
logger.info(f"Sending to Slack: {webhook_url}")

# RIGHT: Mask the URL
def _mask_url(url: str) -> str:
    if "hooks.slack.com" in url:
        # Show only domain
        return "https://hooks.slack.com/services/***"
    return url

logger.info(f"Sending to Slack: {_mask_url(webhook_url)}")
```

### Pitfall 2: Blocking Validation on Slack Failure

```python
# WRONG: Raises exception, fails validation
try:
    self._send_webhook(url, payload)
except Exception as e:
    raise OutputWriteError(f"Slack error: {e}")

# RIGHT: Log error, continue
try:
    self._send_webhook(url, payload)
except Exception as e:
    logger.error(f"Failed to send Slack notification: {e}")
    # Continue - output failures shouldn't fail validation
```

### Pitfall 3: Sending Sensitive Data

```python
# WRONG: Might include sensitive values
{
    "text": f"Row data: {row_dict}"
}

# RIGHT: Only send metrics, not data
{
    "text": f"Metric: {metric_name} = {metric_value}"
}
```

### Pitfall 4: Not Respecting Rate Limits

```python
# WRONG: Rapid-fire messages
for violation in violations:
    self._send_webhook(url, build_message(violation))

# RIGHT: Batch violations into single message
payload = build_message_with_all_violations(violations)
self._send_webhook(url, payload)
```

## Success Criteria

- [ ] SlackOutput class implemented with OutputTarget protocol
- [ ] Message formatting with Block Kit (success and failure variants)
- [ ] Configuration validation (webhook URL, options)
- [ ] Environment variable substitution for webhook URL
- [ ] Notification filtering (notify_on_success, notify_on_failure)
- [ ] Violation details included (with max_violations limit)
- [ ] Mentions support (mention_on_failure)
- [ ] Error handling (network errors, timeouts)
- [ ] Credential masking in logs
- [ ] Unit tests with mocked HTTP requests
- [ ] Documentation in CUSTOM_OUTPUTS.md
- [ ] Example configuration file
- [ ] Registered in plugin system

## Timeline

Estimated: 2-3 hours

1. Implementation (90 min): Core plugin, message formatting
2. Testing (45 min): Unit tests, manual webhook test
3. Documentation (30 min): CUSTOM_OUTPUTS.md, example config
4. Integration (15 min): Register plugin, update docs

## References

- Slack Incoming Webhooks: https://api.slack.com/messaging/webhooks
- Slack Block Kit: https://api.slack.com/block-kit
- Slack Block Kit Builder: https://app.slack.com/block-kit-builder
- Task 19.12.2: Microsoft Teams webhook (similar pattern)
- Task 19.12.3: Email notification (similar pattern)
- `src/quivra/output/plugins.py`: Existing output plugins
- `docs/PLUGINS.md`: Plugin system documentation
- `docs/CUSTOM_OUTPUTS.md`: Output plugin guide

## Future Enhancements

### Phase 2 Features (Not in this task)

1. **Rich Formatting**:
   - Charts/graphs in messages (using Slack chart URLs)
   - Trend indicators (↑↓ from previous runs)
   - Color-coded sections

2. **Interactive Messages**:
   - Buttons to acknowledge/dismiss alerts
   - Actions to trigger revalidation
   - Links to detailed dashboards

3. **Threading**:
   - Thread replies for detailed violations
   - Keep main channel clean with summaries

4. **Adaptive Messages**:
   - Different formats based on severity
   - Escalation for repeated failures
   - Digest mode (batch multiple results)

5. **Advanced Configuration**:
   - Multiple webhooks (different channels for different results)
   - Conditional routing based on metrics
   - Template customization

## Notes

- Keep implementation simple and focused for v1
- Prioritize reliability over features
- Document security best practices (webhook URL handling)
- Consider that outputs are "best effort" - failures shouldn't break validation
- Message formatting should work well on mobile Slack clients
- Keep messages concise - link to detailed reports for full info
