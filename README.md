# Quivra  

*Aim fast. Measure true.*

> **Quivra** bundles every file, join, and metric you need into one lightning-fast quality-scoring pipeline—powered by [Polars](https://www.pola.rs/) and declared in plain YAML.

---

## Why Quivra?

| What you get | How it helps |
|--------------|--------------|
| **One-file config** | Swap data sources or metrics without touching Python. |
| **Lazy, columnar engine** | Handles multi-GB CSV/JSON on a laptop using Polars + Apache Arrow. |
| **Extensible plug-ins** | Add a new quality metric with `@register`—no core patching. |
| **Impact, vertical, horizontal views** | Ask “How did my score converge?” or “Which inputs drive the final KPI?” in a single run. |
| **Solid logs & dry-run validation** | Catch schema mistakes before you wait for compute. |
| **Apache 2.0-licensed & lightweight** | Zero vendor lock-in, install via `pip` in under 10 s. |

---

## Quick-start

```bash
# 1. install
pip install quivra                 # from PyPI once released
# or, from source:
git clone https://github.com/yzm1/quivra && cd quivra
pip install -e .

# 2. run the example
python -m quivra -c example.yaml
```

You’ll see a tidy Markdown table like:

```markdown
| estimator          | column | metric              | value |
|--------------------|--------|---------------------|-------|
| convergence_check  | score_A| convergence_delta   | 0.02  |
| bc_e_to_n2         | —      | pearson_r           | 0.83  |
```

---

## Key concepts

| Term | One-liner |
|------|-----------|
| **Dataset** | Logical table built by joining any number of files. |
| **View** | How Quivra slices that table (`vertical-iter`, `vertical-multi`, `horizontal`, `impact`). |
| **Estimator** | A config block: pick a dataset + view + metrics. |
| **Metric** | A callable that takes a Polars slice and returns a scalar. Registered via `@register`. |

---

## Minimal config (`example.yaml`)

```yaml
datasets:
- name: fusion_demo
  files:
    - {alias: mid, path: runs/intermediate.csv, cols: [item,iteration,A,B,C], rename: {A: key}}
    - {alias: fin, path: runs/final.json,        cols: [key,N2]}
  join:
    - {left: mid.key, right: fin.key, how: inner}

estimators:
- name: convergence_check
  dataset: fusion_demo
  view: vertical-iter
  id_col: item
  order_col: iteration
  default_metrics: [completeness_pct]
  column_metrics:
    - {cols: ["^score_.*$"], metrics: [convergence_delta]}

- name: drivers
  dataset: fusion_demo
  view: impact
  predictors: [B,C]
  targets: [N2]
  default_metrics: [pearson_r, linreg_r2]
```

Run:

```bash
python -m quivra -c example.yaml --out report.csv
```

---

## CLI cheatsheet

| Command | What it does |
|---------|--------------|
| `python -m quivra -c cfg.yaml` | Execute pipeline, print table. |
| `--out results.csv` | Write CSV instead of console. |
| `--validate-only`   | Parse YAML & build DAG without running metrics. |
| `--list-metrics`    | Show every registered metric & one-line doc. |
| `--log-level DEBUG` | Verbose logging for troubleshooting. |

---

## Adding your own metric

```python
# metrics/entropy.py
import polars as pl
from quivra.registry import register

@register
class Entropy:
    """Shannon entropy of a numeric column."""
    name = "entropy"
    def __call__(self, df: pl.LazyFrame):
        p = df.to_series().value_counts(normalize=True)["counts"]
        import numpy as np
        return float(-(p * np.log2(p)).sum())
```

The class is auto-discovered on next run.

---

## Typical user questions and corresponding views

| User Question | View That Solves It |
|---------------|----------------------|
| “Did metric X stabilize over successive runs?” | `vertical-iter` |
| “Compare today’s run across every item.” | `vertical-multi` |
| “Check all columns from step A to step F in one row.” | `horizontal` |
| “Which inputs explain my final score?” | `impact` |

---

## Contributing

1. Fork & `git clone`
2. `pip install -e ".[dev]"`  
3. `pytest` – all green  
4. Submit a PR; small, focussed changes win fastest review.

We follow **Black** + **Flake8**—pre-commit hooks included.

---

## License

Quivra is distributed under the **Apache License 2.0**.  
You may freely use, modify, and distribute it—commercially or otherwise—provided you comply with the terms in `LICENSE` and keep the accompanying `NOTICE` file.

**Tip:** add `# SPDX-License-Identifier: Apache-2.0` to new source files to make licensing clear in automated scans.

---

## Going Forward

[Project Roadmap](docs/PLAN.md)  
Explore the future direction and planned features of Quivra in the [PLAN.md](docs/PLAN.md) document.

---

*© 2025 — Quivra project. No arrows were harmed in the making of this software.*
