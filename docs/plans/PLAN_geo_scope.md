# Planning Document: Geospatial Bounding Box Scope Example

**Task**: 11.6.4  
**File**: examples/custom_scopes/geo.py  
**Complexity**: Medium  
**Owner**: A1  
**Dependencies**: 11.6.3 (CUSTOM_SCOPES.md documentation - completed)

---

## Overview

Create an example custom scope that filters datasets to geographic bounding boxes. This demonstrates how to implement custom scopes for spatial data filtering, useful for:
- Location-based data quality checks
- Regional data validation
- Geospatial data pipelines
- Territory-specific metrics

---

## Goals

1. Demonstrate custom scope implementation following the documented API
2. Provide production-quality geospatial filtering example
3. Show how to validate spatial configuration
4. Illustrate scope capabilities and metadata usage

---

## Design

### Architecture

```
GeoBoundingBoxScope (Scope)
  ├── Options Model: GeoBoundingBoxOptions
  ├── Validation: Column existence, coordinate ranges
  ├── Filtering: Latitude/longitude bounds
  └── Metadata: Bounding box coordinates
```

### Components

#### 1. Options Model (`GeoBoundingBoxOptions`)

```python
class GeoBoundingBoxOptions(BaseScopeOptions):
    """Options for geographic bounding box filtering."""
    
    lat_column: str
    lon_column: str
    min_lat: float  # Range: -90 to 90
    max_lat: float
    min_lon: float  # Range: -180 to 180
    max_lon: float
    
    # Optional features
    inclusive: bool = True  # Include boundary points
    wrap_longitude: bool = False  # Handle date line crossing
```

**Validation Rules**:
- Latitude: -90 ≤ lat ≤ 90
- Longitude: -180 ≤ lon ≤ 180
- min_lat < max_lat
- min_lon < max_lon (unless wrap_longitude=True)

#### 2. Scope Implementation

**Class**: `GeoBoundingBoxScope`

**Attributes**:
- `scope_name = "geo_bounding_box"`
- `options_model = GeoBoundingBoxOptions`
- `provides_capabilities = {ScopeCapability.PROVIDES_FULL_DATASOURCE}`

**Methods**:

1. `validate_options_against_schema()`:
   - Check lat_column and lon_column exist in dataframe
   - Validate coordinate ranges
   - Check min < max constraints

2. `generate_slices()`:
   - Filter dataframe to bounding box
   - Handle inclusive/exclusive boundaries
   - (Optional) Handle date line crossing
   - Yield filtered dataframe with metadata

**Metadata Structure**:
```python
{
    "scope": "geo_bounding_box",
    "bounding_box": {
        "lat": [min_lat, max_lat],
        "lon": [min_lon, max_lon]
    },
    "inclusive": True,
    "rows_in_region": count
}
```

---

## Implementation Plan

### Phase 1: Basic Implementation

1. Create `GeoBoundingBoxOptions` Pydantic model
   - Required fields: lat_column, lon_column, min/max coordinates
   - Add coordinate range validators

2. Implement `GeoBoundingBoxScope` class
   - Inherit from `Scope`
   - Set scope_name and options_model
   - Define capabilities

3. Implement validation method
   - Check column existence
   - Validate coordinate ranges
   - Check min < max

4. Implement slice generation
   - Filter to bounding box using Polars
   - Count rows in region
   - Yield slice with metadata

### Phase 2: Documentation

1. Add comprehensive docstrings
2. Create YAML configuration example
3. Add usage instructions
4. Document common use cases

### Phase 3: Optional Enhancements

Consider adding (if time permits):
- Date line crossing support (`wrap_longitude`)
- Multiple bounding boxes
- Shape file support (polygons)
- Distance-based filtering

---

## Configuration Example

```yaml
analysis_tasks:
  - name: validate_sf_bay_area
    dataset:
      type: file
      path: data/locations.csv
    scope: geo_bounding_box
    scope_options:
      lat_column: latitude
      lon_column: longitude
      min_lat: 37.0
      max_lat: 38.5
      min_lon: -123.0
      max_lon: -121.5
    checks:
      - row_count
      - column_null_percentage
    expected_ranges:
      row_count:
        min: 100

  - name: validate_nyc_metro
    dataset:
      type: file
      path: data/stores.parquet
    scope: geo_bounding_box
    scope_options:
      lat_column: lat
      lon_column: lng
      min_lat: 40.4
      max_lat: 41.0
      min_lon: -74.3
      max_lon: -73.7
    checks:
      - row_count
      - column_count
```

---

## Testing Strategy

### Test Cases

1. **Basic Filtering**:
   - Create test dataframe with known coordinates
   - Apply bounding box filter
   - Verify correct rows are included/excluded

2. **Boundary Cases**:
   - Points exactly on boundaries (inclusive/exclusive)
   - Empty results (no points in box)
   - All points in box

3. **Validation**:
   - Missing columns (should raise ConfigError)
   - Invalid coordinate ranges
   - min > max errors

4. **Edge Cases**:
   - Null/NaN coordinates
   - Coordinates outside valid ranges
   - Single point datasets

### Example Test

```python
def test_geo_bounding_box():
    import polars as pl
    from examples.custom_scopes.geo import GeoBoundingBoxScope
    
    # Create test data
    df = pl.DataFrame({
        "id": [1, 2, 3, 4],
        "lat": [37.5, 38.0, 36.5, 37.8],
        "lon": [-122.5, -122.0, -122.5, -121.5]
    })
    
    # Configure scope
    scope = GeoBoundingBoxScope()
    options = GeoBoundingBoxOptions(
        lat_column="lat",
        lon_column="lon",
        min_lat=37.0,
        max_lat=38.5,
        min_lon=-123.0,
        max_lon=-121.5
    )
    
    # Generate slices
    slices = list(scope.generate_slices(df.lazy(), task, options))
    
    # Verify: Should include rows 1, 2, 4 (in bounds)
    assert len(slices) == 1
    result_df = slices[0][0].collect()
    assert len(result_df) == 3
    assert set(result_df["id"]) == {1, 2, 4}
```

---

## Success Criteria

- [ ] GeoBoundingBoxOptions model defined with validation
- [ ] GeoBoundingBoxScope class implements Scope interface
- [ ] Correctly filters data to bounding box
- [ ] Validates column existence and coordinate ranges
- [ ] Includes comprehensive docstrings
- [ ] Provides usage example in `__main__`
- [ ] Works with YAML configuration
- [ ] Handles edge cases gracefully

---

## API Reference

**Scope Protocol** (from `quivra.scopes.strategies.base`):
- `scope_name: str` - Unique identifier
- `options_model: Type[BaseScopeOptions]` - Config model
- `provides_capabilities: set[ScopeCapability]` - What scope provides
- `validate_options_against_schema()` - Validate configuration
- `generate_slices()` - Yield (dataframe, metadata) tuples

**Decorator**: `@register_scope(name)` from `quivra.scopes`

**Capabilities**: Use `ScopeCapability.PROVIDES_FULL_DATASOURCE` since we yield filtered dataframes

---

## Notes

- Keep implementation simple and focused
- Prioritize clarity over features
- Follow patterns from built-in scopes
- Ensure example is self-contained and runnable
- Geographic coordinates: lat ∈ [-90, 90], lon ∈ [-180, 180]
