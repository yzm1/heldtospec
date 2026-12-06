# API and configuration versioning

HeldToSpec has three distinct versions:

- the installed package version, available as `heldtospec.__version__` and through
  `heldtospec --version`;
- the YAML configuration schema version, currently `v0.2`;
- the serialized `ValidationResult` envelope version, currently `2.0`.

The package and configuration schema use independent versions. HeldToSpec
`0.4.0` still reads configuration schema `v0.2`.
Neither package nor configuration versions imply a result-envelope version.

## Configuration schema

An explicit version is recommended:

```yaml
version: "v0.2"

sources:
  - name: my_data
    files:
      - alias: main
        path: data.csv

validate:
  - name: check_data
    dataset: my_data
    scope: table
    checks: [row_count]
```

When `version` is absent, the migrator treats configs using current top-level
vocabulary (`sources`, `datasets`, `data_sources`, `validate`, or
`analysis_tasks`) as the current schema. Other shapes are treated as legacy
`v0.1` input and migrated to `v0.2` when possible.

Use the migration command to preview or write an upgrade:

```bash
heldtospec migrate config old.yaml --dry-run
heldtospec migrate config old.yaml -o upgraded.yaml
```

An in-place migration creates `old.yaml.bak` by default. Use `--no-backup` only
when you do not want that backup. The migrator refuses to rewrite a config that
declares a version newer than it supports.

## Python API

The supported import surface is the set exported by `heldtospec.__all__`. Primary
entry points include:

```python
from heldtospec import RootConfig, ValidationResult, validate, validate_config

result = validate("config.yaml")
if not result.passed:
    for violation in result.violations:
        print(violation)
```

`validate_config(...)` performs the data-free validation mode. The package also
exports exception types, `MetricResult`, `register`, `register_scope`, and `ExitCode`;
inspect `heldtospec.__all__` for the exact installed-version list.

## CLI exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Invalid configuration |
| 2 | Data loading or ingest error |
| 3 | Threshold violation |
| 4 | Metric execution error |
| 5 | Unexpected internal error |
| 6 | Partial success under degradation mode |
| 7 | Plugin error |
| 8 | Timeout |
| 9 | Cancellation |

Scripts should compare numeric codes or use `heldtospec.ExitCode` from Python.

## Metric identifiers

Metrics are identified by their registered name. A metric specification is
either a bare string or a mapping with `name` and `parameters`:

```yaml
checks:
  - row_count
  - name: range_check
    parameters:
      min: 0
      max: 100
```

There is no per-metric `version` key. Metric parameter metadata and callable
signatures are validated against the installed registry, so pin the HeldToSpec
package when reproducibility across deployments matters.

## Output compatibility

The direct CLI JSON, CSV, and Parquet formats serialize the result table. YAML
and JUnit use their validation-report formatters. Configured JSON output targets
default to the full envelope with run metadata, pass/fail state, and
violations. Consumers should choose one output mode, pin the package version,
and validate the fields they rely on rather than assuming every format shares a
single wire format. All runtime output implementations consume the same
`ValidationResult` instance; `ValidationResult.to_dict()` and `to_json()` are
the canonical full envelope when a consumer needs every field.

## Upgrade practice

1. Pin a compatible package range in deployment dependencies.
2. Keep `version: "v0.2"` in checked-in configs.
3. Preview config migrations and review the diff before writing.
4. Test CLI exit codes and parsed output fields in CI when upgrading.

See the [configuration reference](CONFIG_REFERENCE.md), [CLI reference](CLI.md),
and repository [changelog](https://github.com/yzm1/heldtospec/blob/main/CHANGELOG.md).
