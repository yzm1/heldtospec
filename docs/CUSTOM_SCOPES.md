# Custom Scopes

Scopes decide what data slice a metric receives. A custom scope is a subclass
of `Scope` registered under the name used by `validate[].scope`.

Built-in names are `table`, `each_column`, `each_row`, `per_group`, `sampled`,
`partitioned`, `windowed`, `column_range`, and `correlation`. Third-party names
are loaded from the `heldtospec.scopes` entry-point group.

## Implement a scope

This example filters a dataset to a geographic bounding box and yields one
LazyFrame:

```python
from typing import Any, Iterator

import polars as pl
from pydantic import Field

from heldtospec import ScopeCapability, register_scope
from heldtospec.config import AnalysisTask, BaseScopeOptions
from heldtospec.errors import ConfigError, ScopeError
from heldtospec.scopes import Scope


class GeoBoundingBoxOptions(BaseScopeOptions):
    lat_column: str = Field(description="Latitude column")
    lon_column: str = Field(description="Longitude column")
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float


@register_scope("geo_bounding_box")
class GeoBoundingBoxScope(Scope):
    options_model = GeoBoundingBoxOptions
    provides_capabilities = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        if not isinstance(parsed_options, GeoBoundingBoxOptions):
            raise ScopeError("Internal scope-options type mismatch")

        missing = [
            column
            for column in (parsed_options.lat_column, parsed_options.lon_column)
            if column not in available_columns
        ]
        if missing:
            raise ConfigError(f"Task '{task_name}' is missing columns: {missing}")
        if parsed_options.min_lat > parsed_options.max_lat:
            raise ConfigError("min_lat must not exceed max_lat")
        if parsed_options.min_lon > parsed_options.max_lon:
            raise ConfigError("min_lon must not exceed max_lon")

    def generate_slices(
        self,
        dataframe: pl.LazyFrame,
        task_config: AnalysisTask,
        validated_options: BaseScopeOptions,
    ) -> Iterator[tuple[Any, dict[str, Any]]]:
        if not isinstance(validated_options, GeoBoundingBoxOptions):
            raise ScopeError("Internal scope-options type mismatch")
        opts = validated_options

        filtered = dataframe.filter(
            (pl.col(opts.lat_column) >= opts.min_lat)
            & (pl.col(opts.lat_column) <= opts.max_lat)
            & (pl.col(opts.lon_column) >= opts.min_lon)
            & (pl.col(opts.lon_column) <= opts.max_lon)
        )

        yield (
            filtered,
            {
                "scope": self.scope_name,
                "task_name": task_config.name,
            },
        )
```

`@register_scope` assigns the class's `scope_name`, so it does not need to be
repeated in the class body.

## Use it in YAML

Import the module before calling `heldtospec.validate`, or install it through an
entry point. Then use the registered name normally:

```yaml
sources:
  - name: locations
    files:
      - alias: input
        path: data/locations.parquet

validate:
  - name: bay_area_quality
    dataset: locations
    scope: geo_bounding_box
    scope_options:
      lat_column: latitude
      lon_column: longitude
      min_lat: 37.0
      max_lat: 38.0
      min_lon: -122.5
      max_lon: -121.5
    checks: [row_count]
```

## Package entry point

```toml
[project.entry-points."heldtospec.scopes"]
geo_bounding_box = "my_package.scopes:GeoBoundingBoxScope"
```

During discovery HeldToSpec loads the class, verifies that it subclasses `Scope`,
and registers it under the entry-point name.

## Required class members

| Member | Purpose |
|---|---|
| `options_model` | Pydantic model used to parse `scope_options` |
| `provides_capabilities` | Capabilities made available to metrics |
| `validate_options_against_schema(...)` | Validate parsed options against actual column names |
| `generate_slices(...)` | Yield `(slice_data, context_metadata)` pairs |

The base `get_validated_options()` method parses the task's options with
`options_model`, then calls `validate_options_against_schema()`.

`BaseScopeOptions` already supplies `columns` and `exclude_columns`. A custom
scope may use the base class's `resolve_columns()` helper to apply those
filters.

## Capabilities

Use members of `ScopeCapability` only:

| Capability | Meaning |
|---|---|
| `ITERATES_OVER_COLUMNS` | Metrics operate on columns selected from the slice |
| `PROVIDES_AGGREGATE_SLICE` | A multi-column aggregate slice is available |
| `PROVIDES_FULL_DATASOURCE` | The full source-shaped slice is available |
| `PROVIDES_PREDICTOR_TARGET_PAIR` | Predictor/target data is available |
| `ACCEPTS_DATASOURCE_GROUPING` | Grouping is supported |
| `ACCEPTS_DATASOURCE_ORDERING` | Ordering is supported |
| `ACCEPTS_COLUMN_RANGE_SLICING` | A horizontal column range is supported |

HeldToSpec compares a metric's required capabilities with this set before running
the task. The same set selects the evaluator for a third-party scope, in this
order:

| Capability | Evaluator behavior |
|---|---|
| `PROVIDES_PREDICTOR_TARGET_PAIR` | Pass the `(predictors, target)` pair to metrics declaring `predictor_target` input |
| `ITERATES_OVER_COLUMNS` | Run `slice` checks once per yielded slice and `column` checks once per selected column |
| `PROVIDES_AGGREGATE_SLICE` or `PROVIDES_FULL_DATASOURCE` | Apply configured `slice` metrics once to every yielded slice |

A custom scope must declare at least one of those data-shape capabilities.
Transformation capabilities such as grouping and ordering do not select an
evaluator by themselves. Built-in scopes use explicit dispatch so their public
behavior remains stable even if their capability sets evolve.

Metric input mode is independent of scope capability. Custom metrics default to
`column`; use `@register(input_mode="slice")` for a complete-frame metric or
`@register(input_mode="predictor_target")` for correlation input. HeldToSpec
rejects a scope that cannot supply the declared shape.

## Test the scope

```python
import polars as pl

from heldtospec.config import AnalysisTask
from heldtospec.scopes import get_scope


def test_geo_scope():
    frame = pl.LazyFrame(
        {
            "latitude": [37.5, 38.5, 37.8],
            "longitude": [-122.0, -121.0, -122.2],
        }
    )
    task = AnalysisTask(
        name="geo",
        dataset="locations",
        scope="geo_bounding_box",
        scope_options={
            "lat_column": "latitude",
            "lon_column": "longitude",
            "min_lat": 37.0,
            "max_lat": 38.0,
            "min_lon": -122.5,
            "max_lon": -121.5,
        },
        checks=["row_count"],
    )

    scope = get_scope(task.scope)
    options = scope.get_validated_options(task, frame.collect_schema().names())
    slices = list(scope.generate_slices(frame, task, options))

    assert len(slices) == 1
    assert slices[0][0].collect().height == 2
```

Also test invalid options, missing columns, empty frames, and compatibility with
each metric intended for the scope.

## See also

- [Plugin System](plugins.md)
- [Custom Metrics](CUSTOM_METRICS.md)
- [Configuration Reference](CONFIG_REFERENCE.md)
