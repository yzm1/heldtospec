# Get started with HeldToSpec

Run your first data-quality gate in less than 10 minutes.

## What HeldToSpec does

HeldToSpec provides **open-source data quality gates for batch pipelines**.
Define what good data looks like in reviewable YAML, enforce the same rules
with the installed command-line executable or Python API, and use structured
results and exit codes in CI or orchestrated batch jobs. The calling pipeline
does not need to use Python. Polars powers supported lazy and columnar paths.

## Prerequisites

- Python 3.10 through 3.14
- Basic familiarity with YAML and command-line tools

## Install HeldToSpec

Use a virtual environment and install the core distribution from PyPI.

```bash
python -m pip install heldtospec
heldtospec --version
```

### Install from a source checkout

Use this path to run an unreleased revision or develop HeldToSpec.

```bash
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec
pip install -e .
```

The installation provides `heldtospec` on Linux and macOS and
`heldtospec.exe` on Windows. Both names invoke the same command-line interface.
The current distribution still requires a supported Python runtime; it is not
a separately bundled, self-contained binary.

## Run your first quality check

### 1. Prepare sample data

Create `data.csv`:

```csv
id,name,score
1,Alice,95
2,Bob,87
3,Charlie,
4,Diana,92
```

### 2. Create a configuration file

Create `config.yaml`:

```yaml
sources:  # Define your data sources (aliases: data_sources, datasets)
  - name: my_data
    files:
      - alias: csv_file
        path: data.csv

validate:  # Define validation checks (aliases: analysis_tasks)
  - name: basic_quality
    dataset: my_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
      - column_mean
```

### 3. Run HeldToSpec

```bash
heldtospec -c config.yaml
```

**Output** (progress logs go to standard error; `duration_ms` varies by run):

```
                                             Validation Results
┏━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━━━━━━┓
┃ task_name     ┃ metric                 ┃ column ┃ value             ┃ dataset ┃ scope       ┃ duration_ms ┃
┡━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━━━━━━┩
│ basic_quality │ row_count              │        │ 4.0               │ my_data │ each_column │ 2.291       │
│ basic_quality │ column_mean            │ name   │                   │ my_data │ each_column │ 0.524       │
│ basic_quality │ column_null_percentage │ id     │ 0.0               │ my_data │ each_column │ 10.44       │
│ basic_quality │ column_mean            │ id     │ 2.5               │ my_data │ each_column │ 10.44       │
│ basic_quality │ column_null_percentage │ name   │ 0.0               │ my_data │ each_column │ 10.44       │
│ basic_quality │ column_null_percentage │ score  │ 25.0              │ my_data │ each_column │ 10.44       │
│ basic_quality │ column_mean            │ score  │ 91.33333333333333 │ my_data │ each_column │ 10.44       │
└───────────────┴────────────────────────┴────────┴───────────────────┴─────────┴─────────────┴─────────────┘
```

Metric input shape controls dispatch. In this mixed `each_column` task,
`row_count` consumes the complete slice once while the two column metrics run
for each selected column. The aggregate record has `column: null` in structured
output.

You have now run the same validation path you can use in local development,
CI, and an orchestrated batch job.

## Make the check enforceable

### Add a threshold for CI

Update your config to fail when null percentage exceeds 10%:

```yaml
validate:
  - name: basic_quality
    dataset: my_data
    scope: each_column
    checks:
      - column_null_percentage
    thresholds:
      column_null_percentage:
        max: 10.0
```

Run again:

```bash
heldtospec -c config.yaml
echo "Exit code: $?"
```

If any column has >10% nulls, HeldToSpec exits with code `3` (threshold violation).

### Explore more metrics

List all available metrics:

```bash
heldtospec --list-metrics
```

Some popular ones:
- `column_uniqueness_percentage` – % of distinct values
- `column_cardinality` – count of unique values
- `duplicate_row_count` – full-row duplicates
- `column_stddev`, `column_min`, `column_max` – numeric stats

### Choose an output format

- **JSON** for machine parsing: `--format json`
- **CSV** for spreadsheets: `--format csv`
- **Parquet** for large results: `--format parquet --out results.parquet`

### Work with Parquet, HTTP, or S3

HeldToSpec supports:
- Local files: `path: data.csv`, `path: data.parquet`
- HTTP: `path: https://example.com/data.csv`
- S3: `path: s3://bucket/data.parquet` after installing the S3 extra with
  `python -m pip install "heldtospec[s3]"` and configuring credentials for the
  environment

The source `path` syntax is otherwise the same for local and remote files.

### Validate before running

Check your config for typos:

```bash
heldtospec -c config.yaml --validate-config
```

## Optional packages

The ML and LLM metric packages under `packages/` are not published to PyPI.
Install them from a source checkout of the repository:

```bash
python -m pip install ./packages/heldtospec-ml
python -m pip install ./packages/heldtospec-llm
```

Run `python -m pip install "./packages/heldtospec-llm[openai]"` when you
also need the optional OpenAI provider utilities. Without these packages, their
metrics are absent from the registry, and a configuration naming one reports
the missing metric before it runs.

The statistical checks `ks_test` and `population_stability_index` are part of
core. `ks_test` needs SciPy, which the `stats` extra installs:
`python -m pip install "heldtospec[stats]"`. The `packages/heldtospec-stats`
package only keeps its historical Python classes importable for code that
instantiated them directly.

## Optional shell completion

HeldToSpec can install completion for bash, zsh, and fish:

```bash
heldtospec --install-completion
```

Restart the shell or source its configuration file afterward. Use
`heldtospec --show-completion` to print the generated script, and see [Shell
completion](CLI.md#shell-completion) for manual installation and troubleshooting.

## Learn more

- [Configuration Reference](CONFIG_REFERENCE.md) – all YAML options
- [Built-in Metrics](METRICS.md) – metric catalog
- [Custom Metrics](CUSTOM_METRICS.md) – write your own metrics
- [Performance Tips](PERFORMANCE.md) – optimize for large datasets
- [Debugging Guide](DEBUGGING.md) – troubleshoot common issues

## Community and support

- **GitHub Issues**: [https://github.com/yzm1/heldtospec/issues](https://github.com/yzm1/heldtospec/issues)
- **Contributing**: See the [contribution guide](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md)
- **Security**: See the [security policy](SECURITY.md)
