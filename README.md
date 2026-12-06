<p align="center">
  <img src="https://raw.githubusercontent.com/yzm1/heldtospec/main/docs/assets/brand/heldtospec-mark.svg" width="96" alt="HeldToSpec logo">
</p>

<h1 align="center">HeldToSpec</h1>

<p align="center">
  <strong>Define what good data looks like. Hold every run to it.</strong>
  <br>
  Open-source data quality gates for batch pipelines.
</p>

<p align="center">
  <a href="https://opensource.org/licenses/Apache-2.0"><img alt="Apache 2.0 license" src="https://img.shields.io/badge/License-Apache_2.0-4355E5.svg"></a>
  <a href="https://github.com/yzm1/heldtospec/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/yzm1/heldtospec/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://www.python.org/"><img alt="Python 3.10 through 3.14" src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-4355E5"></a>
  <a href="https://github.com/yzm1/heldtospec"><img alt="Development status" src="https://img.shields.io/badge/status-development-E5A329"></a>
</p>

HeldToSpec is a local-first command-line application and Python library that
turns reviewable YAML into explainable quality gates for batch pipelines. Run
it as a command-line process from any job runner, CI system, or
orchestrator—or embed it through the Python API. The surrounding pipeline does
not need to be written in Python.

It is built for the gap between scattered dataframe assertions and a full data
observability platform: more structure around the decision, without another
service to operate.

> HeldToSpec is pre-1.0. The public release covers the core CLI and Python
> library. See [GitHub Releases](https://github.com/yzm1/heldtospec/releases)
> for published versions and the [changelog](https://github.com/yzm1/heldtospec/blob/main/CHANGELOG.md) for compatibility changes.

---

## Quick-start (5 minutes)

Install the core package from PyPI once the release is published.

```bash
python -m pip install heldtospec
```

Create `data.csv` in your current directory.

```csv
id,name
1,Alice
2,Bob
```

Create `my_config.yaml` beside it.

```yaml
# my_config.yaml
sources:
  - name: my_data
    files:
      - alias: main
        path: data.csv

validate:
  - name: quality_checks
    dataset: my_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
      - column_uniqueness_percentage
    thresholds:
      column_null_percentage:
        max: 0.0
```

```bash
heldtospec -c my_config.yaml
```

This spec requires every checked column to contain no null values. The default
table explains what HeldToSpec measured; a threshold violation and the process
exit code express the overall pass/fail decision.

Follow [Getting Started](https://github.com/yzm1/heldtospec/blob/main/docs/GETTING_STARTED.md) for source installation and a failing check. See [the documentation site](https://yzm1.github.io/heldtospec/) for the full guide.

---

## The gap between a check and a platform

Data checks start small and become surprisingly expensive to operationalize.
Each script eventually needs configuration, repeatable execution, stable exit
behavior, structured output, and useful failure evidence. A hosted platform
solves a broader problem, but can be more machinery than a local batch gate
needs. HeldToSpec focuses on that enforcement layer:

| Principle | HeldToSpec makes it concrete |
|-----------|------------------------------|
| **Review the rule** | Put sources, scopes, checks, thresholds, and outputs in version-controlled YAML. |
| **Run one definition** | Use the same planner, evaluator, result model, and exit semantics through the command-line executable and Python API. |
| **Understand the decision** | Emit measurements, violations, and structured results instead of a bare boolean. |

“Spec” has two concrete forms in HeldToSpec. A **validation configuration**
defines an executable metric-and-threshold pipeline. A [**data
contract**](https://github.com/yzm1/heldtospec/blob/main/docs/CONTRACTS.md) defines dataset schema, constraints, ownership,
consumers, and selected service-level checks, then maps supported declarations
to executable validation. They are separate artifacts for separate workflows;
both are reviewable YAML.

## What makes it practical

| What you get | How it helps |
|--------------|--------------|
| **Reviewable definitions** | Change quality policy without burying it in application code or CI glue. |
| **Automation contract** | Gate a job with documented exit codes and consume versioned structured results. |
| **Local-first operation** | Keep execution and data in infrastructure you control; no hosted service is required. |
| **Polars-powered engine** | Use lazy, columnar execution on supported file and metric paths. |
| **Python extension points** | Add metrics, sources, scopes, hooks, and outputs without patching core. |

## Is HeldToSpec a fit?

HeldToSpec is designed for data engineers who own reliable batch pipelines. It
fits when reviewable YAML, single-host execution, machine-readable results,
and Python extension points match your workflow. It is not a transformation
engine, catalog, scheduler, distributed compute engine, or continuous stream
processor.

See [Choosing HeldToSpec](https://github.com/yzm1/heldtospec/blob/main/docs/CHOOSING_HELDTOSPEC.md) for the tradeoffs, alternative
operating models, and current limitations. Benchmark claims are scoped by the
[published methodology and machine-readable baselines](https://github.com/yzm1/heldtospec/blob/main/benchmarks/README.md),
not presented as guarantees for every dataset or host.

## Supported environment

HeldToSpec supports Python 3.10 through 3.14. Linux is the primary CI platform;
Windows and macOS endpoint jobs run manually while the repository is private
and automatically once it is public. Optional connectors require their
documented extras and external services. See the
[maintenance policy](https://github.com/yzm1/heldtospec/blob/main/docs/MAINTENANCE.md) for version and deprecation rules.

---

## Supported data sources

- **Local Files:** CSV, TSV, JSON, JSONL/NDJSON, Parquet, Arrow/Feather,
  Avro, Excel, YAML, TOML, XML, SQLite, and DuckDB.
- **Table Formats:** Delta Lake and Apache Iceberg.
- **Remote Files:** HTTP/HTTPS, S3, Google Cloud Storage, and Azure storage
  through the documented connector extras.
- **Databases:** PostgreSQL, MySQL, SQLite, and other databases supported by
  ConnectorX.

Some sources require optional dependencies. See the [configuration
reference](https://github.com/yzm1/heldtospec/blob/main/docs/CONFIG_REFERENCE.md#sources) for exact fields, extras, path
resolution, and execution limits.

## Documentation

- [Getting Started](https://github.com/yzm1/heldtospec/blob/main/docs/GETTING_STARTED.md): Setup and first steps
- [Choosing HeldToSpec](https://github.com/yzm1/heldtospec/blob/main/docs/CHOOSING_HELDTOSPEC.md): Fit, non-goals, tradeoffs, and alternatives
- [Examples](https://github.com/yzm1/heldtospec/blob/main/docs/examples.md): Runnable scenarios with prerequisites and expected outcomes
- [Brand Guide](https://github.com/yzm1/heldtospec/blob/main/docs/BRAND.md): Positioning, voice, naming, logo assets, and color
- [Configuration Reference](https://github.com/yzm1/heldtospec/blob/main/docs/CONFIG_REFERENCE.md): Complete YAML schema
- [Built-in Metrics](https://github.com/yzm1/heldtospec/blob/main/docs/METRICS.md): Complete list of built-in metrics
- [Custom Metrics Quick Start](https://github.com/yzm1/heldtospec/blob/main/docs/CUSTOM_METRICS_QUICKSTART.md): Write and load a project metric
- [Performance Guide](https://github.com/yzm1/heldtospec/blob/main/docs/PERFORMANCE.md): Optimization tips
- [Benchmark Methodology](https://github.com/yzm1/heldtospec/blob/main/benchmarks/README.md): Workloads, baselines, and regression rules
- [Privacy and Network Access](https://github.com/yzm1/heldtospec/blob/main/docs/PRIVACY.md): Telemetry policy and opt-in network behavior
- [Maintenance Policy](https://github.com/yzm1/heldtospec/blob/main/docs/MAINTENANCE.md): Supported versions and deprecation policy
- [Development and Architecture](https://github.com/yzm1/heldtospec/blob/main/docs/DEVELOPMENT.md): Runtime design and contributor workflow
- [Plugin System](https://github.com/yzm1/heldtospec/blob/main/docs/plugins.md): Custom data loaders
- [Debugging Guide](https://github.com/yzm1/heldtospec/blob/main/docs/DEBUGGING.md): Troubleshooting common issues

---

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md) for the full
development setup, required checks, compatibility expectations, and pull-request
process.

We use **Ruff** for formatting and linting.

---

## Community and project policies

- [Support](https://github.com/yzm1/heldtospec/blob/main/SUPPORT.md)
- [Contributing](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md)
- [Governance](https://github.com/yzm1/heldtospec/blob/main/GOVERNANCE.md)
- [Code of Conduct](https://github.com/yzm1/heldtospec/blob/main/CODE_OF_CONDUCT.md)
- [Security](https://github.com/yzm1/heldtospec/blob/main/SECURITY.md)
- [Citation](https://github.com/yzm1/heldtospec/blob/main/CITATION.cff)

---

## Credits

**HeldToSpec** is developed and maintained by **Yali Zak-Malkin** (yalizakmalkin@gmail.com).

- GitHub: [yzm1](https://github.com/yzm1)
- LinkedIn: [yzm-sw](https://www.linkedin.com/in/yzm-sw/)

---

## License

Apache License 2.0. See [LICENSE](https://github.com/yzm1/heldtospec/blob/main/LICENSE) for details.

*© 2025-2026 — HeldToSpec project.*
