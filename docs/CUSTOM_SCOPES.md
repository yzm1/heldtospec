# Custom Scopes Guide

This guide explains how to implement custom scopes (slicing strategies) for Quivra.

---

## What Are Scopes?

Scopes define how data is partitioned before metrics are applied. Built-in scopes include:

| Scope | Description |
|-------|-------------|
| `table` | Entire dataset as one slice |
| `each_column` | Each column separately |
| `each_row` | Each row separately |
| `per_group` | Group by specified columns |
| `sampled` | Random sample of data |
| `partitioned` | Partition by column values |
| `windowed` | Time-based windows |
| `column_range` | Range of columns |
| `correlation` | Column pairs for correlation |

---

## Scope Architecture

All scopes inherit from `Scope` abstract base class and use the `@register_scope` decorator:

```
Scope (ABC)
  ├── TableScope ("table")
  ├── EachColumnScope ("each_column")
  ├── PerGroupScope ("per_group")
  ├── SampledScope ("sampled")
  └── YourCustomScope ("your_scope")
```

---

## Creating a Custom Scope

### Step 1: Define Options Model

Create a Pydantic model for your scope's configuration:

```python
from pydantic import Field
from quivra.config import BaseScopeOptions

class GeoBoundingBoxOptions(BaseScopeOptions):
    """Options for geographic bounding box scope."""
    
    lat_column: str = Field(..., description="Column containing latitude")
    lon_column: str = Field(..., description="Column containing longitude")
    min_lat: float = Field(..., description="Minimum latitude")
    max_lat: float = Field(..., description="Maximum latitude")
    min_lon: float = Field(..., description="Minimum longitude")
    max_lon: float = Field(..., description="Maximum longitude")
```

### Step 2: Implement Scope Class

```python
from typing import Any, Iterator
import polars as pl
from quivra.config import AnalysisTask, BaseScopeOptions
from quivra.capabilities import ScopeCapability
from quivra.scopes.strategies.base import Scope
from quivra.scopes import register_scope

@register_scope("geo_bounding_box")
class GeoBoundingBoxScope(Scope):
    """Scope that filters to a geographic bounding box."""
    
    scope_name = "geo_bounding_box"
    options_model = GeoBoundingBoxOptions
    
    # Define what this scope provides
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }
    
    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        """Validate that required columns exist."""
        opts = parsed_options
        for col in [opts.lat_column, opts.lon_column]:
            if col not in available_columns:
                raise ConfigError(
                    f"Column '{col}' not found in task '{task_name}'. "
                    f"Available: {available_columns}"
                )
    
    def generate_slices(
        self,
        dataframe: pl.LazyFrame,
        task_config: AnalysisTask,
        validated_options: BaseScopeOptions,
    ) -> Iterator[tuple[Any, dict[str, Any]]]:
        """Generate a single slice filtered to the bounding box."""
        opts = validated_options
        
        # Filter to bounding box
        filtered = dataframe.filter(
            (pl.col(opts.lat_column) >= opts.min_lat) &
            (pl.col(opts.lat_column) <= opts.max_lat) &
            (pl.col(opts.lon_column) >= opts.min_lon) &
            (pl.col(opts.lon_column) <= opts.max_lon)
        )
        
        # Yield single slice with context metadata
        yield filtered, {
            "scope": self.scope_name,
            "bounding_box": {
                "lat": [opts.min_lat, opts.max_lat],
                "lon": [opts.min_lon, opts.max_lon],
            }
        }
```

### Step 3: Register Your Scope

The `@register_scope` decorator automatically registers your scope. To use it:

**Option A: Import in your script**
```python
# my_scopes.py
from quivra.scopes import register_scope
from quivra.scopes.strategies.base import Scope

@register_scope("my_custom_scope")
class MyCustomScope(Scope):
    ...

# main.py
import my_scopes  # Import triggers registration
import quivra
```

**Option B: Entry point (for packages)**
```toml
# pyproject.toml
[project.entry-points."quivra.scopes"]
geo_bounding_box = "my_package.scopes:GeoBoundingBoxScope"
```

---

## Using Custom Scopes in Config

Once registered, use your scope in YAML configs:

```yaml
validate:
  - name: check_geo_region
    scope: geo_bounding_box
    scope_options:
      lat_column: latitude
      lon_column: longitude
      min_lat: 37.0
      max_lat: 38.0
      min_lon: -122.5
      max_lon: -121.5
    default_metrics:
      - row_count
      - null_count
```

---

## Scope Capabilities

Scopes declare their capabilities via `provides_capabilities`:

| Capability | Description |
|------------|-------------|
| `ITERATES_OVER_COLUMNS` | Metrics process one column at a time from the slice |
| `PROVIDES_AGGREGATE_SLICE` | Yields a multi-column slice for whole-slice metrics |
| `PROVIDES_FULL_DATASOURCE` | Yields the entire data source as a single slice |
| `PROVIDES_PREDICTOR_TARGET_PAIR` | Yields `(X, y)` for correlation analysis |
| `ACCEPTS_DATASOURCE_GROUPING` | Can process data grouped by given columns |
| `ACCEPTS_DATASOURCE_ORDERING` | Can process data ordered by given columns |
| `ACCEPTS_COLUMN_RANGE_SLICING` | Selects a horizontal subset via `start_col,end_col` |

These are the complete contents of `ScopeCapability` (`src/quivra/capabilities.py`).
Referencing a name that isn't in that enum raises `AttributeError` at
class-definition time, i.e. on import - not at run time.

Capabilities help the engine optimize execution and validate metric compatibility.

---

## Abstract Methods to Implement

### `validate_options_against_schema`

```python
def validate_options_against_schema(
    self,
    parsed_options: BaseScopeOptions,
    available_columns: list[str],
    task_name: str,
) -> None:
    """Validate options against actual schema.
    
    Called after Pydantic validation. Use this to check:
    - Column existence
    - Column type compatibility
    - Cross-field validation
    
    Raise ConfigError for validation failures.
    """
```

### `generate_slices`

```python
def generate_slices(
    self,
    dataframe: pl.LazyFrame,
    task_config: AnalysisTask,
    validated_options: BaseScopeOptions,
) -> Iterator[tuple[Any, dict[str, Any]]]:
    """Generate data slices for metric computation.
    
    Yields:
        Tuple of (slice_data, context_metadata)
        - slice_data: LazyFrame, Series, or scalar
        - context_metadata: Dict with scope context (e.g., column name, group key)
    """
```

---

## Complete Example: Rolling Window Scope

```python
from typing import Any, Iterator
import polars as pl
from pydantic import Field
from quivra.config import AnalysisTask, BaseScopeOptions
from quivra.capabilities import ScopeCapability
from quivra.scopes.strategies.base import Scope
from quivra.scopes import register_scope
from quivra.errors import ConfigError

class RollingWindowOptions(BaseScopeOptions):
    """Options for rolling time window scope."""
    
    time_column: str = Field(..., description="Timestamp column")
    window_size: str = Field(..., description="Window size (e.g., '7d', '1h')")
    step: str = Field(default="1d", description="Step between windows")

@register_scope("rolling_window")
class RollingWindowScope(Scope):
    """Scope that generates rolling time windows."""
    
    scope_name = "rolling_window"
    options_model = RollingWindowOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
    }
    
    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        opts = parsed_options
        if opts.time_column not in available_columns:
            raise ConfigError(
                f"Time column '{opts.time_column}' not found in task '{task_name}'"
            )
    
    def generate_slices(
        self,
        dataframe: pl.LazyFrame,
        task_config: AnalysisTask,
        validated_options: BaseScopeOptions,
    ) -> Iterator[tuple[Any, dict[str, Any]]]:
        opts = validated_options
        
        # Use Polars rolling window functionality
        df = dataframe.collect()
        time_col = opts.time_column
        
        # Sort by time
        df = df.sort(time_col)
        
        # Generate windows using Polars rolling
        window_df = df.rolling(
            index_column=time_col,
            period=opts.window_size,
            offset="-" + opts.window_size,
        )
        
        for window_start, window_data in window_df:
            yield window_data.lazy(), {
                "scope": self.scope_name,
                "window_start": window_start,
                "window_size": opts.window_size,
            }
```

---

## Testing Custom Scopes

```python
import pytest
import polars as pl
from quivra.scopes import get_scope
from quivra.config import AnalysisTask

def test_custom_scope_registration():
    """Test that custom scope is registered."""
    scope = get_scope("geo_bounding_box")
    assert scope.scope_name == "geo_bounding_box"

def test_custom_scope_generates_slices():
    """Test slice generation."""
    scope = get_scope("geo_bounding_box")
    
    df = pl.LazyFrame({
        "latitude": [37.5, 38.5, 37.8],
        "longitude": [-122.0, -121.0, -122.2],
        "value": [1, 2, 3],
    })
    
    task = AnalysisTask(
        name="test",
        scope="geo_bounding_box",
        scope_options={
            "lat_column": "latitude",
            "lon_column": "longitude",
            "min_lat": 37.0,
            "max_lat": 38.0,
            "min_lon": -122.5,
            "max_lon": -121.5,
        },
        default_metrics=["row_count"],
    )
    
    opts = scope.get_validated_options(task, ["latitude", "longitude", "value"])
    slices = list(scope.generate_slices(df, task, opts))
    
    assert len(slices) == 1
    result_df = slices[0][0].collect()
    assert len(result_df) == 2  # Only 2 points in bounding box
```

---

## See Also

- [Metrics Reference](METRICS.md) - Built-in metrics
- [Custom Metrics Guide](CUSTOM_METRICS.md) - Creating custom metrics
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML configuration options
