# Getting Started with HeldToSpec

Welcome! This guide will get you up and running with HeldToSpec in less than 10 minutes.

## What is HeldToSpec?

HeldToSpec provides **open-source data quality gates for Python pipelines**.
Define what good data looks like in reviewable YAML, enforce the same rules with
the CLI or Python library, and use structured results and exit codes in CI or
orchestrated batch jobs. Polars powers supported lazy and columnar paths.

## Prerequisites

- Python 3.10 or newer
- Basic familiarity with YAML and command-line tools

## Installation

### From source

```bash
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec
pip install -e .
```

### Optional Features

HeldToSpec has optional packages for ML and LLM metrics. They live in this
repository under `packages/` and are **not published to PyPI**, so the
commands below need a source checkout — `pip install heldtospec` alone does not
provide them, and neither does `heldtospec[all]`, whose extras cover optional
*dependencies* rather than these distributions.

Without them, `linreg_r2` and the LLM metrics are simply absent from the
registry; a config naming one fails with `Metric '<name>' not found`.

**ML Metrics (scikit-learn, etc.):**
```bash
pip install -e .
pip install -e packages/heldtospec-ml
```

**LLM Metrics (core heuristics):**
```bash
pip install -e .
pip install -e packages/heldtospec-llm
```

Install `pip install -e "packages/heldtospec-llm[openai]"` as well when using the
optional OpenAI provider utilities.

### Shell Completion (Optional)

HeldToSpec supports command-line completion for bash, zsh, and fish shells. To enable:

**Automatic Installation:**
```bash
heldtospec --install-completion
# Completion will be installed for your current shell
# Restart your shell or source your rc file
```

**View Completion Script:**
```bash
heldtospec --show-completion
# Outputs the completion script for your shell
```

After installation, you'll get autocomplete for:
- Commands: `heldtospec profile`, `heldtospec infer`, `heldtospec diff`, and the other
  subcommands listed in the [CLI reference](CLI.md#subcommands).
- Flags: `--config`, `--format`, `--help`, etc.

For detailed setup and troubleshooting, see [Shell Completion](CLI.md#shell-completion) in the CLI docs.

## Quick Start: Your First Quality Check

### Step 1: Prepare Sample Data

Create `data.csv`:

```csv
id,name,score
1,Alice,95
2,Bob,87
3,Charlie,
4,Diana,92
```

### Step 2: Create a Config File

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

### Step 3: Run HeldToSpec

```bash
heldtospec -c config.yaml
```

**Output:**

```
# Analysis Results

| task_name     | metric                   | value  | ...
|---------------|--------------------------|--------|...
| basic_quality | row_count                | 4      | ... (once for the slice)
| basic_quality | column_null_percentage   | 0.0    | ... (for 'id')
| basic_quality | column_mean              | 2.5    | ... (for 'id')
| basic_quality | column_null_percentage   | 0.0    | ... (for 'name')
| basic_quality | column_mean              | None   | ... (for 'name')
| basic_quality | column_null_percentage   | 25.0   | ... (for 'score')
| basic_quality | column_mean              | 91.33  | ... (for 'score')
```

Metric input shape controls dispatch. In this mixed `each_column` task,
`row_count` consumes the complete slice once while the two column metrics run
for each selected column. The aggregate record has `column: null` in structured
output.

**Congratulations!** You've run your first data quality pipeline.

## Next Steps

### Add Thresholds for CI/CD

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

### Explore More Metrics

List all available metrics:

```bash
heldtospec --list-metrics
```

Some popular ones:
- `column_uniqueness_percentage` – % of distinct values
- `column_cardinality` – count of unique values
- `duplicate_row_count` – full-row duplicates
- `column_stddev`, `column_min`, `column_max` – numeric stats

### Output Formats

- **JSON** for machine parsing: `--format json`
- **CSV** for spreadsheets: `--format csv`
- **Parquet** for large results: `--format parquet --out results.parquet`

### Work with Parquet, HTTP, or S3

HeldToSpec supports:
- Local files: `path: data.csv`, `path: data.parquet`
- HTTP: `path: https://example.com/data.csv`
- S3: `path: s3://bucket/data.parquet` after installing the S3 extra with
  `pip install -e ".[s3]"` and configuring credentials for the environment

The source `path` syntax is otherwise the same for local and remote files.

### Validate Before Running

Check your config for typos:

```bash
heldtospec -c config.yaml --validate-config
```

## Learn More

- [Configuration Reference](CONFIG_REFERENCE.md) – all YAML options
- [Built-in Metrics](METRICS.md) – metric catalog
- [Custom Metrics](CUSTOM_METRICS.md) – write your own metrics
- [Performance Tips](PERFORMANCE.md) – optimize for large datasets
- [Debugging Guide](DEBUGGING.md) – troubleshoot common issues

## Community & Support

- **GitHub Issues**: [https://github.com/yzm1/heldtospec/issues](https://github.com/yzm1/heldtospec/issues)
- **Contributing**: See the [contribution guide](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md)
- **Security**: See the [security policy](https://github.com/yzm1/heldtospec/blob/main/SECURITY.md)

Happy data quality checking! 🚀
