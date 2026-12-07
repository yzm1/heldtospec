# 20. Output target plugin system

Date: 2026-01-04

## Status

Accepted (implementation aligned 2026-08-24)

## Context

HeldToSpec currently supports hardcoded output formats: JSON, CSV, Parquet, stdout. Users need to send results to:
- Observability platforms (Datadog, Grafana, Prometheus)
- Alerting systems (PagerDuty, Slack, email)
- Data warehouses (BigQuery, Snowflake)
- Custom webhooks

Hardcoding each destination doesn't scale.

## Decision

Implement extensible output targets using the plugin architecture (ADR-0015).

### Interface

```python
from typing import Any, Protocol

from heldtospec import ValidationResult


class OutputTarget(Protocol):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Write one completed validation result to the target."""
        ...
```

The registration name is supplied by the decorator or the entry-point name;
output classes do not need a `name` property.

### Registration

```python
from typing import Any

from heldtospec import ValidationResult
from heldtospec.output import OutputTarget, register_output


@register_output("datadog")
class DatadogOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        api_key = config["api_key"]
        tags = config.get("tags", [])
        # Push metrics to Datadog
```

Installable plugins expose the class through the `heldtospec.outputs` entry-point
group. Import-time decorator registration remains useful for in-process
extensions.

### Config usage

```yaml
outputs:
  # Built-in outputs
  - type: json
    path: results/output.json
  
  - type: parquet
    path: results/output.parquet
  
  # Plugin output (hypothetical; no such package exists)
  - type: datadog
    api_key: ${DATADOG_API_KEY}
    tags:
      - env:prod
      - service:heldtospec
  
  # Built-in HTTP outputs
  - type: slack
    webhook_url: ${SLACK_WEBHOOK}
    channel: "#data-quality"
    notify_on_success: false  # notify_on_failure defaults to true
  
  - type: webhook
    url: https://api.example.com/validation-results
    method: POST
    headers:
      Authorization: Bearer ${API_TOKEN}
```

### Built-in outputs

| Type | Description |
|------|-------------|
| `json` | JSON file |
| `csv` | CSV file |
| `parquet` | Parquet file |
| `stdout` | Console output |
| `junit` | JUnit XML file |
| `webhook` | Generic HTTP POST or PUT |
| `s3` | JSON or CSV object in S3 |
| `slack` | Slack incoming webhook |
| `teams` | Microsoft Teams incoming webhook |
| `email` | SMTP email |
| `prometheus` | Prometheus textfile or Pushgateway |

### Example plugin outputs

This table is hypothetical. No `heldtospec-datadog`, `heldtospec-pagerduty` or
`heldtospec-bigquery` package exists; `slack` and `webhook` are the built-in
outputs listed above.

| Type | Package | Description |
|------|---------|-------------|
| `datadog` | heldtospec-datadog | Datadog metrics/events |
| `slack` | core | Slack notifications |
| `pagerduty` | heldtospec-pagerduty | PagerDuty alerts |
| `webhook` | core | Generic HTTP POST |
| `bigquery` | heldtospec-bigquery | BigQuery table append |

## Consequences

### Positive
- Users can send results anywhere
- Core doesn't bloat with integrations
- Third-party plugins possible
- Consistent config syntax for all outputs

### Negative
- More abstraction to maintain
- Plugin errors may be harder to debug
- Config validation varies per plugin

### Mitigations
- Built-in `webhook` covers many custom cases
- Clear error messages with plugin name
- Schema validation per output type

## References

- ADR-0015: Plugin Architecture
- [Current output-plugin guide](../CUSTOM_OUTPUTS.md)
