"""
Example: Geospatial Bounding Box Scope

This example demonstrates how to create a custom scope that filters
datasets to geographic bounding boxes. Useful for:
- Location-based data quality checks
- Regional data validation
- Geospatial data pipelines
- Territory-specific metrics

Usage:
    sources:
      - name: locations
        files:
          - alias: locations
            path: data/locations.csv

    validate:
      - name: validate_sf_bay_area
        dataset: locations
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

Installation:
    No additional dependencies required (uses built-in Polars)

Coordinate System:
    - Latitude: -90 (South Pole) to +90 (North Pole)
    - Longitude: -180 (West) to +180 (East)
"""

from typing import Any, Iterator

import polars as pl
from pydantic import Field, field_validator

from heldtospec.capabilities import ScopeCapability
from heldtospec.config import AnalysisTask, BaseScopeOptions
from heldtospec.errors import ConfigError
from heldtospec.log import logger
from heldtospec.scopes import register_scope
from heldtospec.scopes.strategies.base import Scope


class GeoBoundingBoxOptions(BaseScopeOptions):
    """Options for geographic bounding box filtering.

    Filters data to points within a rectangular geographic region
    defined by minimum and maximum latitude/longitude coordinates.
    """

    lat_column: str = Field(
        ..., description="Column containing latitude values (-90 to 90)"
    )
    lon_column: str = Field(
        ..., description="Column containing longitude values (-180 to 180)"
    )
    min_lat: float = Field(..., description="Minimum latitude (southern boundary)")
    max_lat: float = Field(..., description="Maximum latitude (northern boundary)")
    min_lon: float = Field(..., description="Minimum longitude (western boundary)")
    max_lon: float = Field(..., description="Maximum longitude (eastern boundary)")
    inclusive: bool = Field(
        True, description="Include boundary points (use >= and <= instead of > and <)"
    )

    @field_validator("min_lat", "max_lat")
    @classmethod
    def validate_latitude(cls, v: float) -> float:
        """Validate latitude is in valid range."""
        if not -90 <= v <= 90:
            raise ValueError(f"Latitude must be between -90 and 90, got {v}")
        return v

    @field_validator("min_lon", "max_lon")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        """Validate longitude is in valid range."""
        if not -180 <= v <= 180:
            raise ValueError(f"Longitude must be between -180 and 180, got {v}")
        return v

    @field_validator("max_lat")
    @classmethod
    def validate_lat_order(cls, v: float, info) -> float:
        """Validate max_lat > min_lat."""
        if "min_lat" in info.data and v <= info.data["min_lat"]:
            raise ValueError(
                f"max_lat ({v}) must be greater than min_lat ({info.data['min_lat']})"
            )
        return v

    @field_validator("max_lon")
    @classmethod
    def validate_lon_order(cls, v: float, info) -> float:
        """Validate max_lon > min_lon."""
        if "min_lon" in info.data and v <= info.data["min_lon"]:
            raise ValueError(
                f"max_lon ({v}) must be greater than min_lon ({info.data['min_lon']})"
            )
        return v


@register_scope("geo_bounding_box")
class GeoBoundingBoxScope(Scope):
    """Scope that filters data to a geographic bounding box.

    Filters the dataset to include only rows where the latitude and
    longitude fall within the specified rectangular region.

    Example:
        # San Francisco Bay Area
        scope: geo_bounding_box
        scope_options:
          lat_column: latitude
          lon_column: longitude
          min_lat: 37.0    # Southern boundary
          max_lat: 38.5    # Northern boundary
          min_lon: -123.0  # Western boundary
          max_lon: -121.5  # Eastern boundary
    """

    scope_name = "geo_bounding_box"
    options_model = GeoBoundingBoxOptions

    # This scope provides filtered dataframes
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        """Validate that required columns exist in the dataset.

        Args:
            parsed_options: Parsed GeoBoundingBoxOptions
            available_columns: List of column names in the dataset
            task_name: Name of the analysis task (for error messages)

        Raises:
            ConfigError: If lat_column or lon_column not found
        """
        opts = parsed_options
        assert isinstance(opts, GeoBoundingBoxOptions)

        # Check latitude column exists
        if opts.lat_column not in available_columns:
            raise ConfigError(
                f"Latitude column '{opts.lat_column}' not found in task '{task_name}'. "
                f"Available columns: {available_columns}"
            )

        # Check longitude column exists
        if opts.lon_column not in available_columns:
            raise ConfigError(
                f"Longitude column '{opts.lon_column}' not found in task '{task_name}'. "
                f"Available columns: {available_columns}"
            )

    def generate_slices(
        self,
        dataframe: pl.LazyFrame,
        task_config: AnalysisTask,
        validated_options: BaseScopeOptions,
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        """Generate a single slice filtered to the bounding box.

        Args:
            dataframe: Input dataframe to filter
            task_config: Analysis task configuration
            validated_options: Validated GeoBoundingBoxOptions

        Yields:
            Single tuple of (filtered_dataframe, metadata)

        Example Metadata:
            {
                "scope": "geo_bounding_box",
                "bounding_box": {
                    "lat": [37.0, 38.5],
                    "lon": [-123.0, -121.5]
                },
                "inclusive": True
            }
        """
        opts = validated_options
        assert isinstance(opts, GeoBoundingBoxOptions)

        # Build filter expression based on inclusive flag
        if opts.inclusive:
            # Include boundary points: >= and <=
            lat_filter = (pl.col(opts.lat_column) >= opts.min_lat) & (
                pl.col(opts.lat_column) <= opts.max_lat
            )
            lon_filter = (pl.col(opts.lon_column) >= opts.min_lon) & (
                pl.col(opts.lon_column) <= opts.max_lon
            )
        else:
            # Exclude boundary points: > and <
            lat_filter = (pl.col(opts.lat_column) > opts.min_lat) & (
                pl.col(opts.lat_column) < opts.max_lat
            )
            lon_filter = (pl.col(opts.lon_column) > opts.min_lon) & (
                pl.col(opts.lon_column) < opts.max_lon
            )

        # Apply filters
        filtered = dataframe.filter(lat_filter & lon_filter)

        logger.info(
            f"Filtering to bounding box: "
            f"lat=[{opts.min_lat}, {opts.max_lat}], "
            f"lon=[{opts.min_lon}, {opts.max_lon}]"
        )

        # Yield single slice with metadata
        metadata = {
            "scope": self.scope_name,
            "bounding_box": {
                "lat": [opts.min_lat, opts.max_lat],
                "lon": [opts.min_lon, opts.max_lon],
            },
            "inclusive": opts.inclusive,
        }

        yield filtered, metadata


if __name__ == "__main__":
    print("Geospatial Bounding Box Scope Example")
    print("=" * 50)
    print()
    print("Example Configuration:")
    print("-" * 50)
    print("""
sources:
  - name: locations
    files:
      - alias: locations
        path: data/locations.csv
  - name: stores
    files:
      - alias: stores
        path: data/stores.parquet

validate:
  # San Francisco Bay Area
  - name: validate_sf_bay_area
    dataset: locations
    scope: geo_bounding_box
    scope_options:
      lat_column: latitude
      lon_column: longitude
      min_lat: 37.0    # Southern boundary
      max_lat: 38.5    # Northern boundary
      min_lon: -123.0  # Western boundary
      max_lon: -121.5  # Eastern boundary
      inclusive: true  # Include boundary points
    checks:
      - row_count

  # New York City Metro Area
  - name: validate_nyc_metro
    dataset: stores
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
""")
    print()
    print("Usage:")
    print("  1. Import in your config or code:")
    print("     from examples.custom_scopes import geo")
    print("  2. Use 'geo_bounding_box' as the scope in your config")
    print("  3. Specify lat/lon columns and bounding box coordinates")
    print()
    print("Features:")
    print("  - Filters data to rectangular geographic regions")
    print("  - Validates coordinate ranges (-90 to 90 lat, -180 to 180 lon)")
    print("  - Inclusive/exclusive boundary options")
    print("  - Provides filtered dataframe for metric calculation")
    print()
    print("Use Cases:")
    print("  - Regional data quality monitoring")
    print("  - Territory-based analytics")
    print("  - Location-based validation rules")
    print("  - Geospatial data pipelines")
    print()

    # Demo with sample data
    print("Demo:")
    print("-" * 50)

    # Create sample location data
    sample_data = pl.DataFrame(
        {
            "location_id": [1, 2, 3, 4, 5],
            "name": ["SF Downtown", "Oakland", "San Jose", "Los Angeles", "Sacramento"],
            "latitude": [37.78, 37.80, 37.33, 34.05, 38.58],
            "longitude": [-122.42, -122.27, -121.89, -118.24, -121.49],
        }
    )

    print(f"\nSample Data ({len(sample_data)} locations):")
    print(sample_data)

    # Create scope and filter to SF Bay Area
    scope = GeoBoundingBoxScope()
    options = GeoBoundingBoxOptions(
        lat_column="latitude",
        lon_column="longitude",
        min_lat=37.0,
        max_lat=38.5,
        min_lon=-123.0,
        max_lon=-121.5,
    )

    # Validate columns exist
    columns = sample_data.columns
    scope.validate_options_against_schema(options, columns, "demo")
    print("\n✓ Validated: lat/lon columns exist")

    # Filter data manually (demo without full task config)
    filtered_df = sample_data.lazy().filter(
        (pl.col("latitude") >= 37.0)
        & (pl.col("latitude") <= 38.5)
        & (pl.col("longitude") >= -123.0)
        & (pl.col("longitude") <= -121.5)
    )
    result = filtered_df.collect()

    print("\nFiltered to SF Bay Area (lat: 37-38.5, lon: -123 to -121.5):")
    print(f"  Rows in region: {len(result)}/{len(sample_data)}")
    print(f"  Locations: {', '.join(result['name'].to_list())}")
    print(f"\nBounding Box: {options.model_dump()}")
