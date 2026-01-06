# Debugging Guide

This guide lists common Quivra problems and the fastest ways to diagnose them.

## Quick Checklist

- Confirm you can import Quivra: `python -c "import quivra; print(quivra.__version__ if hasattr(quivra,'__version__') else 'ok')"`
- Validate your config first: `quivra -c path/to/config.yaml --validate`
- Turn on more logging (if supported by your environment): re-run and capture full stdout/stderr

## Configuration Problems

### YAML parse errors

Symptoms:
- “YAMLError” / “ScannerError” / “could not find expected ':'”

What to do:
- Ensure your YAML indentation is consistent (spaces, not tabs)
- Confirm lists use `-` and maps use `key: value`
- Try validating with the CLI: `quivra -c config.yaml --validate`

### Unknown metric name

Symptoms:
- “references unknown metric …”

What to do:
- List built-in metrics: `quivra --list-metrics`
- Check spelling/casing in `default_metrics` and `column_metrics`
- If using custom metrics, ensure `metric_packages` includes the importable module

### View/strategy errors

Symptoms:
- Invalid view/strategy name
- Missing required strategy options

What to do:
- Confirm the `view` value matches one of the supported view strategy names
- If you’re using `strategy_options`, confirm the expected keys exist

## Data Ingest Problems

### File not found / wrong path

Symptoms:
- “File not found …”

What to do:
- Confirm the path is correct relative to your working directory
- Prefer absolute paths in CI
- If the error message suggests similar files, check those first

### Remote source failures (S3/HTTP)

Symptoms:
- “Failed to load remote file …”

What to do:
- Check credentials (AWS env vars, profiles) and connectivity
- Try the URL/path outside Quivra first
- For JSON: remote JSON loading is not supported; convert to CSV/Parquet or download locally

### Unsupported file type

Symptoms:
- “Unsupported file type …”

What to do:
- Confirm file extension is recognized (e.g., `.csv`, `.parquet`, `.json`)
- If your source is remote, prefer formats Polars can stream efficiently (CSV/Parquet)

## Pipeline / Execution Problems

### Empty results

Symptoms:
- The pipeline runs but outputs no rows

What to do:
- Confirm `analysis_tasks` exist and reference valid datasets
- Start with a single simple task (e.g., `RowCount`) to ensure the pipeline is wired correctly

### Metric execution failures

Symptoms:
- Exit code indicates errors, or output contains metric error rows

What to do:
- Re-run with minimal config and a single metric
- If the metric is column-based, ensure the dataset contains the expected columns/types

## Reporting Issues

When opening an issue, include:
- The config file (or a minimal redacted version)
- The command you ran
- The full error output and stack trace
- OS + Python version

Security-sensitive reports: see [SECURITY.md](../SECURITY.md).

## Resource Management & Cleanup

Quivra guarantees that resources (files, DB connections) are released even on error.

### Debugging Cleanup
Enable DEBUG logs to see registered resources:
```bash
export QUIVRA_LOG_LEVEL=DEBUG
```
Look for:
- "Registered cleanup task: ..."
- "Executing cleanup task: ..."
- "Global cleanup completed."

crashes without cleanup:
- Ensure `registry.install_signal_handlers()` is called if running as a script.
- `kill -9` (SIGKILL) cannot be caught and will bypass cleanup. Use `kill -15` (SIGTERM).

### Common Issues
- **File Locked**: If a `ManagedTempFile` isn't deleted, check if some other process (or antivirus) locked it.
- **Memory Leak**: Use `ManagedDataFrame` or `@ensure_cleanup` to scope memory usage.
- **Scope Nesting**: Resources registered in a scope are ONLY cleaned when that scope exits.
