# Output Plugins

Output plugins receive completed validation results and send or serialize them
to another destination. HeldToSpec resolves every configured output during
preflight, before loading data or computing metrics. The CLI executes them as
ordered result actions after metric evaluation and before terminal hooks.

## Result interface

An output class implements the `OutputTarget` protocol:

```python
from typing import Any

from heldtospec import ValidationResult
from heldtospec.output import OutputTarget, register_output


@register_output("my_output")
class MyOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        rows = result.results.to_dicts()
        passed = result.passed
        violations = result.violations
        # Send or store rows here.
```

The public result provides the raw Polars `results` DataFrame, normalized
`records`, `passed`, `status`, `exit_code`, `validation_exit_code`,
`violations`, `task_outcomes`, `action_outcomes`, the resolved `config`,
`config_identity`, and `metadata`. The serialized envelope additionally
contains `validation_status`, derived from `validation_exit_code`.
CLI-configured outputs populate metadata with a run ID, UTC timestamp,
duration, HeldToSpec version, metric count, and violation count.
`result.to_dict()` and `result.to_json()` produce the versioned public
envelope; use them instead of assembling a second result shape in a plugin.

## Register an output

Importing a module containing `@register_output` registers it in the current
process. Installable plugins should expose the class through the
`heldtospec.outputs` entry-point group so the CLI can discover it automatically:

```toml
[project.entry-points."heldtospec.outputs"]
my_output = "my_package.outputs:MyOutput"
```

Then select it in YAML:

```yaml
outputs:
  - type: my_output
    destination: "example"
```

`type`, `required`, and `retry` are HeldToSpec action-policy keys. All other keys
are passed unchanged to `write()` as `config`:

```yaml
outputs:
  - type: my_output
    destination: "example"
    required: true
    retry:
      max_attempts: 3
      initial_delay: 1
      max_delay: 30
      backoff_factor: 2
      jitter: true
```

`required` defaults to `false`. Retry fields are optional; without `retry`, an
output is attempted once.

Programmatic `heldtospec.validate()` returns the result without executing the
configuration's output list. A Python application can invoke an output
directly when required:

```python
import heldtospec
from my_package.outputs import MyOutput

result = heldtospec.validate("heldtospec.yaml")
MyOutput().write(result, {"destination": "example"})
```

## Webhook example

```python
from typing import Any

import requests
from heldtospec import ValidationResult
from heldtospec.output import OutputTarget, register_output


@register_output("quality_webhook")
class QualityWebhook(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        url = config.get("url")
        if not url:
            raise ValueError("quality_webhook requires 'url'")

        response = requests.post(
            url,
            json=result.to_dict(),
            headers=config.get("headers", {}),
            timeout=config.get("timeout", 10),
        )
        response.raise_for_status()
```

```yaml
outputs:
  - type: quality_webhook
    url: "https://example.invalid/quality"
    headers:
      Authorization: "Bearer ${QUALITY_API_TOKEN}"
    timeout: 15
```

Do not log webhook URLs or authorization headers: both may contain credentials.

## Built-in outputs

The current built-in registry contains:

| Type | Destination | Required configuration |
|---|---|---|
| `stdout` | Rich terminal table | none |
| `json` | JSON file or stdout | optional `path` |
| `csv` | CSV file or stdout | optional `path` |
| `parquet` | Parquet file | `path` |
| `junit` | JUnit XML file | `path` |
| `webhook` | HTTP POST or PUT | `url` |
| `s3` | JSON or CSV object in S3 | `path` beginning `s3://` |
| `slack` | Slack incoming webhook | HTTPS `webhook_url` |
| `teams` | Microsoft Teams webhook | HTTPS `webhook_url` |
| `email` | SMTP email | `smtp_host`, `from_address`, `to_addresses` |
| `prometheus` | textfile or Pushgateway | `file_path` (or `path`) or `push_gateway` |

Run `heldtospec plugins list --outputs` to inspect output types available in the current
environment, including third-party entry points.

### Local files

```yaml
outputs:
  - type: json
    path: results/validation.json
    indent: 2
    compression: none
  - type: csv
    path: results/validation.csv
    include_header: true
    separator: ","
  - type: parquet
    path: results/validation.parquet
    compression: zstd
  - type: junit
    path: results/validation.xml
```

JSON and CSV accept `compression: gzip`; a `.gz` suffix is added when absent.
Parquet supports the compression algorithms accepted by the implementation:
`zstd`, `gzip`, `snappy`, `lz4`, `brotli`, or `uncompressed`.

### Generic webhook

```yaml
outputs:
  - type: webhook
    url: "${QUALITY_WEBHOOK_URL}"
    method: POST
    headers:
      Authorization: "Bearer ${QUALITY_API_TOKEN}"
    timeout: 10
```

### S3

Install `heldtospec[s3]`, then configure a JSON or CSV object:

```yaml
outputs:
  - type: s3
    path: s3://my-bucket/quality/results.json
    format: json
    compression: none
    aws_profile: my-profile
```

`endpoint_url` is also accepted for S3-compatible storage. The S3 output does
not implement Parquet serialization.

### Slack

```yaml
outputs:
  - type: slack
    webhook_url: "${SLACK_WEBHOOK_URL}"
    notify_on_success: false
    notify_on_failure: true
    include_summary: true
    include_violations: true
    max_violations: 10
```

Optional Slack fields are `channel`, `username`, `icon_emoji`,
`mention_on_failure`, and `timeout`.

### Microsoft Teams

```yaml
outputs:
  - type: teams
    webhook_url: "${TEAMS_WEBHOOK_URL}"
    notify_on_success: false
    include_violations: true
    max_violations: 10
```

Optional Teams fields include `title`, `notify_on_failure`,
`mention_on_failure`, `include_summary`, `timeout`, and `theme_color`.

### Email

```yaml
outputs:
  - type: email
    smtp_host: smtp.example.com
    smtp_port: 587
    use_tls: true
    smtp_username: "${EMAIL_USER}"
    smtp_password: "${EMAIL_PASSWORD}"
    from_address: quality@example.com
    to_addresses: [data-team@example.com]
    notify_on_success: false
```

The email plugin also accepts `use_ssl`, `cc_addresses`, `subject`, summary and
violation controls, `html_format`, and `timeout`.

### Prometheus

Install `heldtospec[observability]`, then write a node-exporter textfile or push to
a Pushgateway:

```yaml
outputs:
  - type: prometheus
    file_path: /var/lib/node_exporter/heldtospec.prom
    job: heldtospec_validation
    metric_prefix: heldtospec
```

Use `push_gateway` instead of `file_path` for a Pushgateway and optionally set
`grouping_key`.

`path` is accepted as an alias for `file_path`, so the same spelling works
across every file-writing output. `file_path` wins if both are given.

## Failure behavior

Configured output attempts append a `configured_output:<type>` entry to
`result.action_outcomes`. Missing or unknown output types and malformed action
policy fail preflight with exit code `1`, before data computation. Runtime
failures are logged and recorded after validation.

An optional output failure leaves the overall `exit_code` unchanged. A failed
`required: true` output promotes the overall exit to plugin error (`7`) when
that has higher precedence. In both cases, `validation_exit_code` and the
serialized envelope's `validation_status` preserve the already-computed
data-quality decision; actions never rewrite metric records or violations.
Plugins should provide enough destination context to diagnose delivery
failures while never including credentials in an exception or log message.

## See also

- [Plugin System](plugins.md)
- [Library Usage](LIBRARY_USAGE.md)
- [CLI Reference](CLI.md)
