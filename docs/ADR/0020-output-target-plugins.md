# 20. Output Target Plugin System

Date: 2026-01-04

## Status

Accepted

## Context

Quivra currently supports hardcoded output formats: JSON, CSV, Parquet, stdout. Users need to send results to:
- Observability platforms (Datadog, Grafana, Prometheus)
- Alerting systems (PagerDuty, Slack, email)
- Data warehouses (BigQuery, Snowflake)
- Custom webhooks

Hardcoding each destination doesn't scale.

## Decision

Implement extensible output targets using the plugin architecture (ADR-0015).

### Interface

```python
from abc import ABC, abstractmethod
from quivra import ValidationResults

class OutputTarget(ABC):
    """Base class for output plugins."""
    
    @abstractmethod
    def write(self, results: ValidationResults, config: dict) -> None:
        """Write validation results to the target."""
        pass
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Unique identifier for this output type."""
        pass
```

### Registration

```python
from quivra import register_output

@register_output("datadog")
class DatadogOutput(OutputTarget):
    name = "datadog"
    
    def write(self, results: ValidationResults, config: dict) -> None:
        api_key = config["api_key"]
        tags = config.get("tags", [])
        # Push metrics to Datadog
```

### Config Usage

```yaml
results:
  # Built-in outputs
  - type: json
    path: results/output.json
  
  - type: parquet
    path: results/output.parquet
  
  # Plugin outputs
  - type: datadog
    api_key: ${DATADOG_API_KEY}
    tags:
      - env:prod
      - service:quivra
  
  - type: slack
    webhook_url: ${SLACK_WEBHOOK}
    channel: "#data-quality"
    notify_on: failure  # success, failure, always
  
  - type: webhook
    url: https://api.example.com/validation-results
    method: POST
    headers:
      Authorization: Bearer ${API_TOKEN}
```

### Built-in Outputs

| Type | Description |
|------|-------------|
| `json` | JSON file |
| `csv` | CSV file |
| `parquet` | Parquet file |
| `stdout` | Console output |

### Example Plugin Outputs

| Type | Package | Description |
|------|---------|-------------|
| `datadog` | quivra-datadog | Datadog metrics/events |
| `slack` | quivra-slack | Slack notifications |
| `pagerduty` | quivra-pagerduty | PagerDuty alerts |
| `webhook` | core | Generic HTTP POST |
| `bigquery` | quivra-bigquery | BigQuery table append |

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

- Task Tracker 11.1: Extensible Output Targets
- ADR-0015: Plugin Architecture
