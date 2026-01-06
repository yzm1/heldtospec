# Quivra CLI Reference

Quivra provides a command-line interface (CLI) to run pipelines, validate configurations, and manage other tasks.

## Usage

```bash
quivra [command] [options]
```

## Global Options

| Option | Description |
|--------|-------------|
| `-c, --config <file>` | Path to a YAML config file. Can be repeated to merge configs. |
| `--out <path>` | Output file path (defaults to stdout). |
| `--format <fmt>` | Output format: `markdown`, `json`, `csv`, `parquet`. |
| `--validate` | Validate config and check metrics availability. |
| `--plan`, `--dry-run` | Show detailed execution plan without running. |
| `--no-cache` | Disable file caching. |
| `--timeout <sec>` | Global timeout in seconds. |
| `-j, --workers <n>` | Number of parallel workers (default: 1). |
| `--degradation-mode <mode>` | 'strict' or 'allow_partial' (default: allow_partial). |
| `--retry-attempts <n>` | Max retry attempts for remote sources (default: 3). |
| `--retry-delay <sec>` | Initial retry delay in seconds (default: 1.0). |

## Output Control

Quivra offers flexible control over logging and output verbosity.

| Option | Description |
|--------|-------------|
| `-v`, `--verbose` | Increase verbosity (e.g., `-v` for DEBUG). |
| `-q`, `--quiet` | Suppress output unless an error occurs. |
| `--log-level <lvl>` | Set explicit log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |

### Examples

**Run cleanly (quiet)**:
```bash
quivra -c config.yaml -q
```

**Debug issues (verbose)**:
```bash
quivra -c config.yaml -v
```

**Dry run (Plan)**:
```bash
quivra -c config.yaml --plan
```

## Commands

### `quivra` (default)
Runs the pipeline defined in the configuration file.

### `quivra contract`
Manage data contracts.
- `lint <file>`: Validate contract syntax.
- `verify <contract> <data>`: Verify data against a contract.

### `quivra watch`
Anomaly detection commands.
- `learn`: Build baselines from run history.
- `run`: Detect anomalies against baselines.
- `status`: Show baseline status.

### `quivra lineage`
Lineage and impact analysis.
- `show`: Visualization.
- `impact`: Analyze impact of changes.
- `deps`: Show dependencies.

### `quivra generate`
Generate synthetic test data based on configuration.

### `quivra diff`
Compare two datasets or schemas.

### `quivra profile`
Profile a dataset to infer schema and statistics.
