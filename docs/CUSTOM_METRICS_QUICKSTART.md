# Write your first custom metric

Use a custom metric when a project-specific rule cannot be expressed with the
[built-in metric library](METRICS.md). This tutorial registers one metric,
loads it from configuration, and runs it through the same evaluator as a
built-in metric.

!!! warning "Custom metrics are trusted code"
    A module listed in `metric_packages` is imported into the HeldToSpec
    process. It can access the same files, environment variables, credentials,
    and network as that process. Review the code before loading it.

## Create the module

Start with this layout:

```text
my-project/
├── config.yaml
├── data.csv
└── my_metrics/
    └── __init__.py
```

Put the metric in `my_metrics/__init__.py`:

```python
import polars as pl

from heldtospec.registry import register


@register(description="Percentage of rows with a non-null id", input_mode="slice")
def required_id_rate(frame: pl.LazyFrame) -> float:
    value = frame.select(pl.col("id").is_not_null().mean() * 100).collect().item()
    return float(value)
```

`@register` makes the function available under its Python name. The `slice`
input mode passes the whole table to one call. Column metrics use the default
`column` input mode instead.

## Load and apply it

Create `data.csv`:

```csv
id,name
1,Ada
,Grace
3,Linus
```

Create `config.yaml`:

```yaml
metric_packages:
  - my_metrics

sources:
  - name: people
    files:
      - alias: main
        path: data.csv

validate:
  - name: required_ids
    dataset: people
    scope: table
    checks:
      - required_id_rate
    thresholds:
      required_id_rate:
        min: 100
```

The `heldtospec` command does not import modules from the current directory, so
put `my-project/` on the import path. From `my-project/`, run:

```bash
PYTHONPATH=. heldtospec -c config.yaml
```

On Windows, or anywhere setting `PYTHONPATH` is awkward, run
`python -m heldtospec -c config.yaml` instead; `python -m` puts the current
directory on the import path.

The metric returns about `66.67`, so the threshold fails and the command exits
with the documented validation-failure code. Change the missing ID to `2` and
run the command again to see a passing result.

## Test the metric directly

Keep metric logic small enough to test without loading a complete
configuration:

```python
import polars as pl
import pytest

from my_metrics import required_id_rate


def test_required_id_rate():
    frame = pl.LazyFrame({"id": [1, None, 3]})
    assert required_id_rate(frame) == pytest.approx(200 / 3)
```

Then add one integration test that calls `heldtospec.validate(...)` with a
minimal configuration. The direct test explains the business rule; the
integration test proves registration, planning, and threshold evaluation work
together.

## Package metrics used by several projects

For shared metrics, publish or install a Python package with a
`heldtospec.metrics` entry point. HeldToSpec discovers installed entry points,
so consuming configurations do not need `metric_packages`.

Continue with the [custom metrics handbook](CUSTOM_METRICS.md) for parameters,
return types, capabilities, packaging, deployment, and larger examples. See
[Security and trust](SECURITY.md#custom-python-extensions) before accepting a
third-party metric package.
