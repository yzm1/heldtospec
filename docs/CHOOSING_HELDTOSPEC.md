# Choosing HeldToSpec

HeldToSpec is a pre-1.0 Python CLI and library for data engineers who want
reproducible data-quality checks defined in YAML and executed locally with
Polars.

## The problem it solves

A data-quality check often starts as a small dataframe script and then needs
stable configuration, repeatable exit behavior, machine-readable results,
history, and integration points. HeldToSpec packages those concerns into one local
pipeline while keeping the checks reviewable as configuration.

The core unit is a YAML-configured validation run. It resolves data sources,
validates the configuration, builds an immutable execution plan, evaluates
metrics and thresholds, and emits one versioned `ValidationResult`. The same
result is available through the CLI and Python library.

## When it fits

HeldToSpec is a good fit when you need:

- batch data-quality gates in a local workflow, CI job, or orchestrated task;
- YAML configuration that can be reviewed separately from application code;
- CSV, JSON, Parquet, database, cloud, or lakehouse sources on one host;
- structured outputs and deterministic exit codes for automation; or
- custom metrics, sources, scopes, hooks, and outputs through Python plugins.

## When it does not fit

Choose another approach when you need:

- a hosted control plane, managed dashboards, or managed incident response;
- a transformation engine, data catalog, or workflow scheduler;
- distributed cluster execution or continuous real-time stream processing;
- a non-Python SDK; or
- a stable 1.0 compatibility commitment today.

HeldToSpec can read large inputs incrementally in supported paths, but a streaming
option does not guarantee bounded memory for every file format, metric, join,
or output. Measure the exact workload before relying on a memory limit.

## How to choose among alternatives

| If you value most | Consider |
|---|---|
| Maximum control inside an existing Polars application | Direct Polars expressions; you own configuration, reporting, history, and compatibility. |
| Schemas expressed and reviewed as Python code | A code-first dataframe validation library. |
| Checks that belong inside a SQL transformation graph | The testing facilities of your transformation tool. |
| Shared dashboards and a managed operational workflow | A hosted data-observability service. |
| Local, YAML-first checks with CLI/library parity and plugin extension points | HeldToSpec. |

These are different operating models, not a universal ranking. Evaluate them
against representative data, required integrations, deployment constraints,
and the maintenance work your team is willing to own.

## Evidence and current limits

- [Getting Started](GETTING_STARTED.md) provides the shortest working path.
- [Library Usage](LIBRARY_USAGE.md) documents the intentional Python API.
- [API Versioning](API_VERSIONING.md) defines the compatibility surfaces.
- [Performance](PERFORMANCE.md) explains optimization and measurement limits.
- [Benchmark methodology](https://github.com/yzm1/heldtospec/blob/main/benchmarks/README.md)
  defines workloads, baselines, regression thresholds, and environment caveats.
- [Maintenance policy](MAINTENANCE.md) states the supported runtime window and
  pre-1.0 deprecation expectations.

Benchmark results are machine-specific evidence, not a guarantee for a
different dataset or host. HeldToSpec is still under active development and has not
yet been published as a public package release.
