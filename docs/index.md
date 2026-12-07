<div class="hts-hero" markdown>

<img class="hts-hero__mark" src="assets/brand/heldtospec-mark.svg" alt="HeldToSpec logo">
<p class="hts-eyebrow">OPEN SOURCE · LOCAL FIRST · AUTOMATION READY</p>

# Define what good data looks like. Hold every run to it.

<p class="hts-hero__lede">HeldToSpec turns version-controlled YAML into
explainable pass/fail decisions wherever batch pipelines run.</p>

<p class="hts-hero__actions">
  <a href="GETTING_STARTED/" class="md-button md-button--primary">Get started</a>
  <a href="CHOOSING_HELDTOSPEC/" class="md-button">See where it fits</a>
</p>

</div>

**Open-source data quality gates for batch pipelines.** HeldToSpec is a
**local-first command-line application and Python library** that turns
reviewable YAML into explainable quality gates for batch pipelines. Run it as
a command-line process from any job runner, CI system, or orchestrator—or embed
it through the Python API. The surrounding pipeline does not need to be written
in Python.

!!! note "Pre-1.0 project"
    HeldToSpec is pre-1.0 and under active development. The released package
    on PyPI covers the core command-line executable and Python library;
    compatibility changes are documented in the
    [changelog](https://github.com/yzm1/heldtospec/blob/main/CHANGELOG.md).

## The gap HeldToSpec fills

Data checks start small and become expensive to operationalize. Each script
eventually needs configuration, repeatable execution, stable exit behavior,
structured output, and useful failure evidence. A hosted platform solves a
broader problem, but can be more machinery than a local batch gate needs.
HeldToSpec provides the enforcement layer between them:

| Principle | What it means |
|-----------|---------------|
| **Review the rule** | Put sources, scopes, checks, thresholds, and outputs in version-controlled YAML. |
| **Run one definition** | Use the same planner, evaluator, result model, and exit semantics through the command-line executable and Python API. |
| **Understand the decision** | Emit measurements, violations, and structured results instead of a bare boolean. |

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
python -m pip install heldtospec
```

Create `data.csv` in your current directory.

```csv
id,name
1,Ada
2,Grace
```

Create `config.yaml` beside it.

```yaml
sources:
  - name: example_data
    files:
      - alias: main
        path: data.csv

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

## Why teams choose it

- **It fits the existing stack.** Launch the command-line executable from the
  job you already operate, or call the Python library in process.
- **The policy is reviewable.** Routine rule changes live in YAML instead of
  application code or CI glue.
- **Failures carry evidence.** Results name measurements and violations and can
  be emitted in formats the next tool can consume.
- **Adoption can stay proportional.** Start with a local file and an exit code;
  add plugins, history, outputs, contracts, and orchestration when needed.
- **Performance claims stay scoped.** Polars provides lazy, columnar paths where
  the source and metric support them, backed by published benchmarks.

## Where it fits

HeldToSpec is designed for data engineers who own reliable batch pipelines. It
is a strong fit for local validation, CI quality gates, and orchestrated tasks
on a single host.

It is not a hosted observability service, transformation engine, catalog,
scheduler, distributed compute engine, or continuous stream processor. See
[Choosing HeldToSpec](CHOOSING_HELDTOSPEC.md) for operating-model comparisons,
tradeoffs, and current limits.

## Explore

- [Getting Started](GETTING_STARTED.md) — complete first-run tutorial
- [Features](FEATURES.md) — implemented capabilities and formats
- [Metrics Library](METRICS.md) — built-in validation metrics
- [Custom Metrics Quick Start](CUSTOM_METRICS_QUICKSTART.md) — write and load a project metric
- [Data Contracts](CONTRACTS.md) — contract structure and verification behavior
- [Examples](examples.md) — configurations for representative workflows
- [Privacy and Network Access](PRIVACY.md) — local behavior and opt-in integrations
- [Maintenance Policy](MAINTENANCE.md) — runtime and compatibility support
- [Brand Guide](BRAND.md) — positioning, voice, naming, and visual assets

HeldToSpec is released under the [Apache 2.0
License](https://github.com/yzm1/heldtospec/blob/main/LICENSE).
