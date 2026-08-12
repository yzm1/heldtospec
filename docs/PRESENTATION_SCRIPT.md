# Quivra Presentation Script
## Introduction & Overview

*Duration: ~15-20 minutes*

---

## SLIDE 1: Title Slide

**[VISUAL: Quivra logo with tagline]**

**Speaker Notes:**

> "Welcome, everyone! Today I'm excited to introduce you to **Quivra** — a modern, declarative data quality pipeline that aims fast and measures true.
>
> Whether you're a data engineer tired of writing boilerplate validation code, a platform team looking to standardize quality checks, or an analyst who needs quick insights into data health — Quivra has something for you."

---

## SLIDE 2: The Data Quality Problem

**[VISUAL: Icons showing broken pipelines, missing data, failed reports]**

**Speaker Notes:**

> "Let's start with a familiar pain point. How many of you have encountered:
>
> - **Silent data corruption** — nulls, duplicates, or schema drift that breaks downstream reports?
> - **Scattered validation logic** — Python scripts here, SQL checks there, nothing standardized?
> - **Slow feedback loops** — you don't find out data is bad until someone complains?
>
> These problems cost organizations millions in bad decisions, wasted engineering time, and broken trust. Traditional solutions require you to write custom code for every check, maintain complex test suites, and hope nothing slips through the cracks."

---

## SLIDE 3: Introducing Quivra

**[VISUAL: Clean YAML config snippet with arrow pointing to results table]**

**Speaker Notes:**

> "Quivra solves this with a simple philosophy: **declare your quality checks in YAML, run a single command, get structured results**.
>
> No Python required for basic use. No complex setup. Just:
>
> 1. Define your data sources
> 2. Specify what metrics you want
> 3. Run `quivra -c config.yaml`
>
> Under the hood, Quivra uses **Polars** — the blazing-fast DataFrame library — so it handles multi-gigabyte files on a laptop without breaking a sweat."

---

## SLIDE 4: Core Value Proposition

**[VISUAL: 6 icons representing each benefit]**

| Benefit | What It Means |
|---------|---------------|
| **One-File Config** | Swap sources, metrics, thresholds without touching code |
| **Lazy Columnar Engine** | Process GB-scale CSV, JSON, Parquet on modest hardware |
| **Extensible Plugins** | Add custom metrics with `@register` — no core patching |
| **Flexible Scopes** | Column checks, grouped analysis, table-wide aggregates |
| **Dry-Run Validation** | Catch config errors before waiting for compute |
| **Apache 2.0 Licensed** | Zero vendor lock-in, pip install in under 10 seconds |

**Speaker Notes:**

> "These six pillars make Quivra unique:
>
> First, the **single YAML config** means anyone on your team can understand and modify quality checks — no Python expertise required.
>
> Second, the **Polars engine** gives you lazy evaluation and columnar processing. I've tested it on billion-row datasets — it handles them elegantly.
>
> Third, **plugins** let you extend Quivra with your domain-specific metrics. Define a function, add `@register`, and you're done.
>
> Fourth, **scopes** give you surgical precision. Check each column independently, group by entity or time, analyze correlations, or validate entire tables.
>
> Fifth, the **dry-run mode** validates your YAML and checks schema compatibility before any expensive computation.
>
> And finally, it's **open source under Apache 2.0** — use it anywhere, contribute if you like, no strings attached."

---

## SLIDE 5: Quick Start Demo (Live or Animated)

**[VISUAL: Terminal showing 3 commands]**

```bash
# 1. Install
pip install quivra

# 2. Create config (or use the interactive builder)
quivra --build-config

# 3. Run
quivra -c my_config.yaml
```

**Speaker Notes:**

> "Let me show you how fast you can get started.
>
> Step one: `pip install quivra`. That's it — no conda environments, no Docker required for basic use.
>
> Step two: Create a config. You can write YAML manually, or run `quivra --build-config` for an interactive wizard that asks what files you want to analyze and generates the YAML for you.
>
> Step three: Run it. You'll get a beautiful Markdown table showing every metric, column, and value. If something fails a threshold, you get a non-zero exit code — perfect for CI/CD."

---

## SLIDE 6: Sample Config Walkthrough

**[VISUAL: Annotated YAML config]**

```yaml
sources:                    # ← Define data sources
  - name: sales_data
    files:
      - alias: transactions
        path: data/sales.csv

validate:                   # ← Define quality checks
  - name: quality_gates
    dataset: sales_data
    scope: each_column      # ← Run on every column
    checks:
      - row_count
      - column_null_percentage
      - column_uniqueness_percentage
    thresholds:             # ← Fail if violated
      column_null_percentage:
        max: 5.0            # No column > 5% nulls
```

**Speaker Notes:**

> "Let's break down a real config.
>
> The **sources** section defines where your data lives. Here we're loading a CSV, but Quivra supports Parquet, JSON, databases, S3 — even Excel files with an optional package.
>
> The **validate** section defines tasks. Each task targets a dataset, specifies a scope (how to slice the data), and lists which checks to run.
>
> Notice the **thresholds** block. This is where Quivra shines for CI/CD. If any column has more than 5% nulls, the command exits with code 3 — your pipeline fails fast, before bad data reaches production."

---

## SLIDE 7: Supported Data Sources

**[VISUAL: Grid of format icons]**

| Category | Formats |
|----------|---------|
| **Local Files** | CSV, TSV, JSON, JSONL, Parquet, Arrow, Excel, YAML, TOML, XML, SQLite |
| **Remote** | S3, HTTP/HTTPS, (GCS coming soon) |
| **Databases** | PostgreSQL, MySQL, SQLite via ConnectorX |

**Speaker Notes:**

> "Quivra is format-agnostic. Load local files in any common format. Connect to S3 or HTTP endpoints for cloud data. Or query directly from Postgres, MySQL, or SQLite.
>
> You can even **join multiple files** within a source definition — inner, left, right, outer joins — all declaratively in YAML.
>
> The optional packages are lightweight: `quivra[db]` for databases, `quivra[excel]` for spreadsheets, `quivra[ml]` for correlation metrics."

---

## SLIDE 8: Analysis Scopes

**[VISUAL: Diagram showing each scope type]**

| Scope | Description | Example Use Case |
|-------|-------------|------------------|
| `each_column` | Metrics per column independently | Null checks on every field |
| `per_group` | Group by column(s), analyze per group | Entity-level trend analysis |
| `table` | Metrics on entire table | Duplicate row detection |
| `column_range` | Subset of columns | Targeted feature validation |
| `correlation` | Pair-wise relationships | Feature engineering QA |
| `row` | Row-level conditions | Business rule validation |

**Speaker Notes:**

> "Scopes are how you tell Quivra what slice of data to analyze.
>
> **each_column** iterates through columns independently — perfect for basic quality checks.
>
> **per_group** lets you group by entity, date, or region and run metrics within each group — essential for time-series stability checks.
>
> **table** scope runs on the full dataset — use it for row counts, duplicate detection, or schema validation.
>
> **correlation** scope calculates relationships between predictor and target columns — Pearson R, linear regression R², and more.
>
> This flexibility means you configure your analysis once and run it consistently every time."

---

## SLIDE 9: Built-In Metrics (68+)

**[VISUAL: Categorized list with icons]**

| Category | Example Metrics |
|----------|-----------------|
| **Statistics** | `row_count`, `column_mean`, `column_stddev`, `column_percentile` |
| **Completeness** | `column_null_percentage`, `column_cardinality`, `column_existence` |
| **Validity** | `allowed_values`, `pattern_match`, `email_format_validity`, `range_check` |
| **Consistency** | `duplicate_row_count`, `schema_match`, `cross_column_consistency` |
| **Referential** | `referential_integrity`, `orphan_record_count` |
| **Stability** | `drift_detection`, `temporal_consistency` |
| **ML Metrics** | `pearson_r`, `linreg_r2` (requires `quivra[ml]`) |
| **LLM Metrics** | `reasoning_coherence`, `reasoning_factuality` (requires `quivra[llm]`) |

**Speaker Notes:**

> "Out of the box, Quivra includes over 68 metrics covering the full spectrum of data quality dimensions.
>
> From basic stats like mean and standard deviation, to completeness checks like null percentages, to validity rules like regex patterns and email formats.
>
> For referential integrity, you can validate foreign keys across tables. For ML workflows, calculate Pearson correlations or R² scores.
>
> And if you're working with LLMs, the experimental `quivra[llm]` package includes coherence and factuality checks — though I recommend using those selectively due to cost."

---

## SLIDE 10: Custom Metrics

**[VISUAL: Python code snippet]**

```python
# custom_metrics.py
import polars as pl
from quivra.registry import register

@register
def revenue_sanity_check(lf: pl.LazyFrame) -> float:
    """Ensure total revenue is positive."""
    df = lf.select(pl.col("revenue").sum()).collect()
    return df.item()

# Use in YAML:
# metric_packages:
#   - custom_metrics
# checks:
#   - revenue_sanity_check
```

**Speaker Notes:**

> "If the built-in metrics don't cover your needs, adding custom ones is trivial.
>
> Write a Python function that takes a Polars LazyFrame and returns a value. Decorate it with `@register`. Done.
>
> In your YAML, add the module to `metric_packages`, then reference your function by name in `checks`.
>
> This design means domain experts can write metrics without understanding Quivra internals, and platform teams can package and distribute them as internal libraries."

---

## SLIDE 11: CLI Power Features

**[VISUAL: Terminal commands with descriptions]**

```bash
# Validate config without running
quivra -c config.yaml --validate-config

# Preview execution plan
quivra -c config.yaml --dry-run

# Output to different formats
quivra -c config.yaml --format json --out results.json

# Interactive config builder
quivra --build-config

# Data profiling
quivra profile data/sales.csv

# Compare two datasets
quivra diff file1.csv file2.csv

# Watch mode for continuous monitoring
quivra watch run -c config.yaml
```

**Speaker Notes:**

> "The CLI is designed for both interactive exploration and CI/CD automation.
>
> Use `--validate-config` to check your config syntax and data source reachability before a long run.
>
> Use `--dry-run` to see exactly what Quivra plans to execute — helpful for debugging complex configs.
>
> Export to JSON, CSV, Parquet, or JUnit format for integration with downstream tools.
>
> The `profile` command infers schema and statistics from a file — great for bootstrapping configs.
>
> The `diff` command compares two datasets for schema or statistical drift.
>
> And `watch` mode continuously monitors your data and detects anomalies against learned baselines."

---

## SLIDE 12: CI/CD Integration

**[VISUAL: GitHub Actions / Jenkins pipeline diagram]**

```yaml
# .github/workflows/data-quality.yml
name: Data Quality Gates
on: [push, schedule]

jobs:
  quality-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install quivra
      - run: quivra -c config.yaml --format junit --out results.xml
      - uses: test-summary/action@v2
        with:
          paths: results.xml
```

**Exit Codes:**
| Code | Meaning |
|------|---------|
| 0 | All checks passed |
| 1 | Configuration error |
| 2 | Execution error |
| 3 | Threshold violation |

**Speaker Notes:**

> "Quivra is built for CI/CD from day one.
>
> Here's a GitHub Actions workflow: install Quivra, run your config, output JUnit format, and publish results to the Actions summary.
>
> The exit codes are standardized: 0 for success, 1 for config errors, 2 for runtime errors, 3 for threshold violations. Your pipeline knows exactly why it failed.
>
> This pattern works identically in Jenkins, GitLab CI, Azure DevOps, or any CI system that runs shell commands."

---

## SLIDE 13: Performance at Scale

**[VISUAL: Benchmark charts]**

| Feature | Benefit |
|---------|---------|
| **Lazy Evaluation** | Data loaded only when metrics need it |
| **Column Pruning** | Only reads columns you reference |
| **Predicate Pushdown** | Filters applied at scan time |
| **Streaming Mode** | Process larger-than-memory datasets |
| **Parallel Execution** | Multi-threaded metric computation |

**Real-World Performance:**
- 10M row CSV: ~2.5 seconds
- 100M row Parquet: ~8 seconds
- 1B row (1BRC challenge): completed with optimized streaming

**Speaker Notes:**

> "Performance was a first-class design goal.
>
> Polars gives us lazy evaluation, so if your config only uses 3 columns, we only read 3 columns — even from a 500-column file.
>
> Predicates push down to the scan layer. Streaming mode handles datasets larger than RAM.
>
> In benchmarks, we've processed 10 million rows in under 3 seconds, 100 million in under 10 seconds, and successfully tackled the 1 Billion Row Challenge.
>
> The recommendation: use Parquet for large files. The compression and columnar layout give massive speedups."

---

## SLIDE 14: Extensibility & Plugin System

**[VISUAL: Plugin architecture diagram]**

| Extension Point | Description |
|-----------------|-------------|
| **Custom Metrics** | `@register` decorator for new checks |
| **Custom Data Loaders** | `@register_loader(".ext")` for new file formats |
| **Custom Output Targets** | Extend `OutputTarget` for Slack, S3, databases |
| **Custom Scopes** | Define new analysis patterns |

**Speaker Notes:**

> "Quivra is designed to be extended, not forked.
>
> Beyond custom metrics, you can register custom file loaders for proprietary formats. You can create output plugins that send results to Slack, write to a database, or push to monitoring systems.
>
> The plugin API is versioned and stable, so your extensions won't break on upgrades.
>
> All of this is done through decorators and simple class inheritance — no monkey-patching required."

---

## SLIDE 15: Configuration Inheritance

**[VISUAL: Config file hierarchy]**

```
base.yaml        → Global defaults
  ├── dev.yaml      → Dev environment overrides
  ├── staging.yaml  → Staging thresholds
  └── prod.yaml     → Strict production rules
```

```yaml
# prod.yaml
inherit: base.yaml

validate:
  - name: strict_quality
    thresholds:
      column_null_percentage:
        max: 1.0  # Stricter than base
```

**Speaker Notes:**

> "For enterprise environments, Quivra supports config inheritance.
>
> Define a base config with common sources and metrics. Then create environment-specific overlays that tighten or relax thresholds.
>
> Production might allow 1% nulls while development allows 20%. Both inherit the same metric definitions — no duplication, no drift.
>
> Run with `quivra -c base.yaml -c prod.yaml` and configs merge intelligently."

---

## SLIDE 16: Advanced Features

**[VISUAL: Feature icons grid]**

| Feature | Description |
|---------|-------------|
| **Data Contracts** | Define and verify schemas as contracts |
| **Anomaly Detection** | Learn baselines, detect drift automatically |
| **Lineage Tracking** | Visualize upstream/downstream dependencies |
| **Test Data Generation** | Generate synthetic data from profiles |
| **History Tracking** | Compare results across runs |

**Speaker Notes:**

> "Beyond the core validation engine, Quivra includes several advanced capabilities.
>
> **Data Contracts** let you define expected schemas and verify datasets against them — essential for producer-consumer data handoffs.
>
> **Anomaly Detection** learns normal patterns from historical runs and alerts when metrics drift beyond expected ranges.
>
> **Lineage** commands show you which tables depend on which sources — invaluable for impact analysis.
>
> **Test Data Generation** creates synthetic datasets matching your schema — great for development and testing.
>
> These are building blocks for a complete data observability platform."

---

## SLIDE 17: When to Use Quivra

**[VISUAL: Use case icons]**

| Use Case | Why Quivra |
|----------|------------|
| **ETL Quality Gates** | Fail pipelines before bad data propagates |
| **Data Onboarding** | Profile and validate new data sources |
| **Regression Testing** | Ensure transformations don't break expectations |
| **SLA Monitoring** | Continuous validation with threshold alerts |
| **ML Feature Stores** | Validate feature distributions and completeness |
| **Data Mesh Contracts** | Enforce domain-owned data quality standards |

**Speaker Notes:**

> "Where does Quivra fit in your stack?
>
> As a **quality gate** in ETL pipelines — catch issues before they reach the warehouse.
>
> For **data onboarding** — run profiling to understand new sources before integrating them.
>
> In **regression testing** — ensure your dbt models or Spark jobs don't introduce regressions.
>
> For **SLA monitoring** — run Quivra on a schedule and alert when thresholds are breached.
>
> In **ML workflows** — validate feature completeness and distribution stability.
>
> Anywhere you need **consistent, automated, declarative data quality**."

---

## SLIDE 18: Comparison with Alternatives

**[VISUAL: Comparison table]**

| Aspect | Quivra | Great Expectations | dbt Tests | Soda |
|--------|--------|-------------------|-----------|------|
| Config Format | YAML | Python + YAML | SQL + YAML | YAML |
| Engine | Polars | Pandas/Spark | Database | Database/Pandas |
| Learning Curve | Low | Medium-High | Low | Medium |
| Extensibility | Plugin API | Custom Expectations | Macros | Custom checks |
| CI/CD Ready | ✅ Native | ✅ Via CLI | ✅ Native | ✅ Via CLI |
| License | Apache 2.0 | Apache 2.0 | Apache 2.0 | Mixed |

**Speaker Notes:**

> "How does Quivra compare to alternatives?
>
> Versus **Great Expectations**: Quivra is simpler to configure, faster with Polars, and doesn't require understanding Python class hierarchies. GX is more mature and has a larger ecosystem.
>
> Versus **dbt tests**: dbt tests run in the database — great if your data is there, but Quivra handles files, APIs, and cross-source joins that dbt can't.
>
> Versus **Soda**: Similar declarative approach, but Quivra's Polars engine handles local files more efficiently, and the plugin system is more flexible.
>
> Quivra isn't trying to replace these tools — it's designed for teams who want **speed, simplicity, and extensibility** without the overhead."

---

## SLIDE 19: Getting Started Resources

**[VISUAL: QR codes linking to docs]**

| Resource | Link |
|----------|------|
| **GitHub Repository** | github.com/yzm1/quivra |
| **Documentation** | /docs folder or hosted docs |
| **Getting Started Guide** | docs/GETTING_STARTED.md |
| **Configuration Reference** | docs/CONFIG_REFERENCE.md |
| **Metrics Catalog** | docs/METRICS.md |
| **Examples** | /examples directory |

```bash
# Try it now!
pip install quivra
quivra --build-config
```

**Speaker Notes:**

> "Ready to get started?
>
> Install with `pip install quivra` and run the interactive config builder.
>
> The documentation covers everything from basic setup to advanced plugin development.
>
> The `/examples` directory includes real-world configs for common scenarios — CI gates, joins, custom metrics, Slack notifications.
>
> It's Apache 2.0 licensed, so you can use it anywhere. Contributions are welcome!"

---

## SLIDE 20: Summary & Q&A

**[VISUAL: Key takeaways as bullet points]**

### Key Takeaways

1. **Declarative** — Define quality checks in YAML, not code
2. **Fast** — Polars engine handles GB-scale data on a laptop
3. **Flexible** — 68+ metrics, 6 scopes, extensible plugins
4. **CI/CD Native** — Exit codes, JUnit output, threshold violations
5. **Open Source** — Apache 2.0, no vendor lock-in

### The Quivra Philosophy

> *"Aim fast. Measure true."*

Data quality shouldn't require a dedicated team or expensive tooling. With Quivra, any engineer can set up comprehensive quality checks in minutes and trust them to run reliably for years.

**Speaker Notes:**

> "To wrap up:
>
> Quivra is a declarative, fast, flexible data quality pipeline. You write YAML, it runs checks, you get results. It's built for CI/CD, extensible when you need it, and open source forever.
>
> The goal is simple: make data quality accessible to every team, regardless of size or budget.
>
> Thank you for your time! I'm happy to take questions about specific features, integration patterns, or how Quivra might fit your use case."

---

## APPENDIX: Demo Script

For live demos, follow this sequence:

1. **Show installation**: `pip install quivra` (pre-install to save time)
2. **Run interactive builder**: `quivra --build-config`
3. **Show generated YAML**: Cat the output file
4. **Run validation**: `quivra -c config.yaml`
5. **Add a threshold**: Edit YAML to add max null percentage
6. **Show failure**: Modify data to violate threshold, re-run
7. **Export JSON**: `quivra -c config.yaml --format json`
8. **Show metric list**: `quivra --list-metrics`

---

## APPENDIX: FAQ Answers

**Q: Does it work with Spark?**
> Not directly — Quivra uses Polars. However, you can export results and integrate with Spark pipelines, or use it to validate Spark outputs.

**Q: Can I run it in production 24/7?**
> Yes, but Quivra is a batch tool. Use `quivra watch` for scheduled monitoring or trigger it from orchestrators like Airflow.

**Q: How does it handle sensitive data?**
> Quivra processes data locally by default. Use `--redact-secrets` to scrub credentials from logs. For cloud data, configure IAM roles rather than embedding keys.

**Q: What about data lineage?**
> `quivra lineage show` visualizes dependencies between sources defined in your config. It's config-based, not automatic discovery.

**Q: Can I use it with notebooks?**
> Yes! Import `quivra` as a library and run validation programmatically in Jupyter.

---

*Presentation created for Quivra v0.3.0*
*Last updated: January 2026*
