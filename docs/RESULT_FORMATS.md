# Result formats and compatibility

HeldToSpec exposes one in-memory result model and several serialized formats.
Choose a format for its intended use instead of assuming every formatter has
the same document shape.

## Canonical result envelope

`ValidationResult.to_dict()` and `ValidationResult.to_json()` produce the
versioned, complete automation envelope. Configured `json` output targets use
this envelope and include fields such as:

- `schema_version`;
- `exit_code` and `validation_exit_code`;
- `passed`, `status`, and `validation_status`;
- normalized `records` and violations;
- task and output-action outcomes;
- configuration identity; and
- run metadata when the CLI populated it.

The current envelope version is `2.0`. See [API versioning](API_VERSIONING.md)
and the checked-in [result JSON Schema](schemas/heldtospec-result-schema.json).

Configure an envelope written to disk:

```yaml
outputs:
  - type: json
    path: artifacts/heldtospec-result.json
    required: true
```

## Direct CLI exports

The `--format` option selects a presentation or table export for one CLI run.
These formats are not all representations of the canonical envelope.

| Format | Shape | Intended use |
|---|---|---|
| `json` | Array of normalized metric rows | Scripts and tabular interchange |
| `csv` | Metric-row table | Spreadsheets and simple ingestion |
| `parquet` | Typed metric-row table | Analytical tools and larger outputs |
| `yaml` | Human-oriented validation report | Inspection and archived reports |
| `junit` | JUnit XML document | CI test-report integrations |
| `markdown` | Rendered report | Issues, summaries, and review artifacts |

For example:

```bash
heldtospec -c config.yaml --format json --out metric-rows.json
```

Direct JSON and YAML exports do not currently include `schema_version`. Pin the
HeldToSpec package and validate the fields your consumer uses. Use the
configured JSON output or the Python API when a consumer needs the versioned
complete envelope.

## Exit codes remain the gate contract

Serialization does not replace the process exit code. A CLI automation should
check the documented exit code and parse an output only when it needs evidence
or metrics. In particular, code `3` is a completed validation with a threshold
violation, while codes `1`, `2`, and `4` report configuration, data, and metric
failures respectively.

See the [CLI exit-code table](CLI.md#exit-codes) for the complete contract.

## Compatibility policy

- The canonical envelope declares its own `schema_version`.
- Direct table/report formats follow the installed package version until they
  gain an explicit schema version.
- A result-envelope compatibility change requires an envelope version change
  and a changelog entry.
- Adding an optional field is preferred to changing or removing an existing
  field.

Before upgrading HeldToSpec, run a representative gate and validate both its
exit code and the output fields consumed by downstream automation.
