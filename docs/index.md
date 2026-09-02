# HeldToSpec

**Spec-driven data validation for Python pipelines.**

HeldToSpec turns explicit data expectations into reviewable YAML and
repeatable quality decisions. Define what acceptable data means, then enforce
the same validation spec locally, in CI, or inside an orchestrated Python batch
job.

It is a local-first, open-source CLI and library. Your data and execution stay
in infrastructure you control; structured results and documented exit codes
make the decision easy to automate. Polars powers supported lazy and columnar
paths.

!!! note "Pre-1.0 project"
    HeldToSpec is under active development and has not been published as a
    public package release. Install it from a source checkout and expect
    compatibility changes to be documented in the changelog.

## Hold data to the rules your team reviewed

Data expectations often begin as dataframe assertions, notebook cells, and CI
scripts. As a pipeline grows, those checks also need stable configuration,
clear pass/fail behavior, useful failure evidence, and integration points.
HeldToSpec gives those concerns one operating model:

| Step | What it means |
|------|---------------|
| **Declare** | Put sources, scopes, checks, thresholds, and outputs in version-controlled YAML. |
| **Enforce** | Run the same definition through the CLI or Python API wherever the batch job runs. |
| **Explain** | Emit metric records, violations, structured results, and documented exit codes. |

## Two kinds of specification

HeldToSpec uses “spec” as a concrete, reviewable definition—not as a claim that
every workflow must use one document shape.

| Artifact | Use it to |
|----------|-----------|
| **Validation configuration** | Define sources, joins, scopes, metrics, thresholds, runtime behavior, and outputs for an executable validation pipeline. |
| **Data contract** | Define dataset schema, constraints, ownership, consumers, and selected service-level checks, then verify supported declarations against data. |

See [Configuration Reference](CONFIG_REFERENCE.md) and [Data Contracts](CONTRACTS.md)
for their distinct schemas and enforcement semantics.

## Quick start

```bash
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec
pip install -e .
```

Create `config.yaml`:

```yaml
sources:
  - name: example_data
    files:
      - alias: main
        path: examples/infer/data.csv

validate:
  - name: required_values
    dataset: example_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
    thresholds:
      column_null_percentage:
        max: 0.0
```

Then enforce it:

```bash
heldtospec -c config.yaml
```

The command reports what it measured and exits nonzero if the threshold is
violated. The same run can emit JSON, JUnit, CSV, Parquet, Markdown, or YAML for
the next tool in your pipeline.

## Why HeldToSpec

- **Reviewable definitions** keep quality policy out of scattered application
  code and CI glue.
- **CLI and library parity** use the same planner, evaluator, and result model.
- **Automation-ready decisions** combine documented exit codes with versioned
  structured results.
- **Local-first operation** requires no hosted control plane or telemetry
  service.
- **Polars-powered execution** provides lazy, columnar paths where the source
  and metric support them.
- **Python extension points** add metrics, sources, scopes, hooks, and outputs
  without patching core.

## Where it fits

HeldToSpec is designed for data engineers who own correctness in Python batch
pipelines. It is a strong fit for local validation, CI quality gates, and
orchestrated tasks on a single host.

It is not a hosted observability service, transformation engine, catalog,
scheduler, distributed compute engine, or continuous stream processor. See
[Choosing HeldToSpec](CHOOSING_HELDTOSPEC.md) for operating-model comparisons,
tradeoffs, and current limits.

## Explore

- [Getting Started](GETTING_STARTED.md) — complete first-run tutorial
- [Features](FEATURES.md) — implemented capabilities and formats
- [Metrics Library](METRICS.md) — built-in validation metrics
- [Data Contracts](CONTRACTS.md) — contract structure and verification behavior
- [Examples](examples.md) — configurations for representative workflows
- [Privacy and Network Access](PRIVACY.md) — local behavior and opt-in integrations
- [Maintenance Policy](MAINTENANCE.md) — runtime and compatibility support

HeldToSpec is released under the [Apache 2.0
License](https://github.com/yzm1/heldtospec/blob/main/LICENSE).
