# Choosing HeldToSpec

HeldToSpec provides **open-source data quality gates for batch pipelines**:
define what good data looks like, then hold every run to it. It is for data
engineers who want quality rules to be reviewable as configuration, enforceable
wherever a batch job runs, and understandable by both people and automation.

## The problem it solves

A data-quality check often starts as a dataframe assertion or a small script.
That works until a team also needs to answer:

- Where is the accepted definition reviewed and versioned?
- Does development run the same checks as CI and production orchestration?
- Which rule failed, on which slice or column, and by how much?
- Can another tool consume the result without parsing console text?
- Who owns the compatibility, history, and extension behavior around the check?

HeldToSpec packages those operational concerns around the check. A validation
configuration resolves sources, builds an immutable execution plan, evaluates
metrics and thresholds, and emits one versioned `ValidationResult`. The CLI and
Python library expose the same decision model.

## The operating model

HeldToSpec runs next to the pipeline or data it validates. Any job runner that
can launch the installed `heldtospec` command (`heldtospec.exe` on Windows),
read its process exit code, and collect its output can use it; the calling
pipeline does not need to be written in Python. Python applications can instead
call the public library API in process. A typical workflow is:

1. Define sources, checks, thresholds, and outputs in reviewable YAML.
2. Validate the definition before execution and inspect its plan when needed.
3. Launch the command from a local shell, CI job, or orchestrator task—or call
   the Python API in process.
4. Use the exit code to gate the job and structured output for reporting or
   downstream automation.

For schema- and ownership-oriented workflows, a separate data-contract format
records columns, constraints, owners, consumers, and selected service-level
checks. The verifier maps supported contract declarations to the same
validation machinery. See [Data Contracts](CONTRACTS.md) for the exact boundary:
some contract fields are metadata today, and not every possible contract rule
is executable.

## When it fits

HeldToSpec is a good fit when you need:

- batch data-quality gates in local development, CI, or an orchestrated task;
- rules that can be reviewed separately from application code;
- one enforcement path through both a command-line executable and Python API;
- CSV, JSON, Parquet, database, cloud, or lakehouse sources on one host;
- structured results and deterministic exit semantics for automation; or
- custom metrics, sources, scopes, hooks, and outputs through Python plugins.

It is especially useful when scattered dataframe checks have accumulated
their own configuration parsing, reporting, and CI glue, but adopting a hosted
data platform would be disproportionate.

## When it does not fit

Choose another approach when you need:

- a hosted control plane, shared managed dashboards, or managed incident
  response;
- a transformation engine, data catalog, or workflow scheduler;
- distributed cluster execution or continuous real-time stream processing;
- a non-Python SDK; or
- a stable 1.0 compatibility commitment today.

HeldToSpec can read large inputs incrementally on supported paths, but a
streaming option does not guarantee bounded memory for every format, metric,
join, or output. Measure the exact workload before relying on a memory limit.

## How it differs from adjacent approaches

| Approach | Prefer it when | What HeldToSpec adds or changes |
|----------|----------------|----------------------------------|
| **Direct Polars expressions** | Checks naturally live inside one Polars application and your team wants maximum code-level control. | Reviewable YAML, planning, result envelopes, exit semantics, history, and plugin contracts. |
| **Code-first dataframe validation** | Schemas and checks should be authored and reviewed as Python code. | A configuration-first workflow with a language-independent command boundary and no application-code edit for routine policy changes. |
| **Transformation-tool tests** | Checks belong inside a SQL transformation graph and should share its runtime and lineage. | Validation across non-SQL sources and batch workflows outside that graph. |
| **Hosted data observability** | The primary need is a managed control plane, shared dashboards, incident routing, and estate-wide monitoring. | Local execution and ownership with no required service or data-plane dependency. |
| **HeldToSpec** | The primary need is a reviewable validation spec enforced inside batch workflows. | One local command-line/library path from declared expectations to automation-ready decisions. |

These are operating-model differences, not a universal ranking. Evaluate them
against representative data, deployment constraints, required integrations,
and the maintenance work your team is willing to own.

## What the position does not claim

- “Spec-driven” does not mean every YAML field is an executable contract rule.
- “Polars-powered” does not mean every connector, metric, or output remains
  lazy or streaming end to end.
- “Local-first” does not mean network-free: remote inputs and configured output
  integrations make explicit network calls.
- “Automation-ready” does not mean HeldToSpec schedules jobs or operates an
  incident workflow for you.

These boundaries are part of the product position, not footnotes to it.

## Evidence and current limits

- [Getting Started](GETTING_STARTED.md) provides the shortest working path.
- [Library Usage](LIBRARY_USAGE.md) documents the intentional Python API.
- [API Versioning](API_VERSIONING.md) defines the compatibility surfaces.
- [Privacy and Network Access](PRIVACY.md) documents local and opt-in network
  behavior.
- [Performance](PERFORMANCE.md) explains optimization and measurement limits.
- [Benchmark methodology](https://github.com/yzm1/heldtospec/blob/main/benchmarks/README.md)
  defines workloads, histories, regression thresholds, and environment caveats.
- [Maintenance policy](MAINTENANCE.md) states the supported runtime window and
  pre-1.0 deprecation expectations.

Benchmark results are machine-specific evidence, not a guarantee for a
different dataset or host. HeldToSpec is under active development. See
[GitHub Releases](https://github.com/yzm1/heldtospec/releases) for published versions.
