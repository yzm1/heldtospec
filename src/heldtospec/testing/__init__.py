"""
Testing utilities for HeldToSpec plugin development.

This module provides fixtures, utilities, and helpers for testing HeldToSpec plugins.
It includes:
- Mock data generators (DataFrames, CSV, JSON, Parquet)
- Configuration builders
- Validation result assertions
- Plugin registration helpers
- Temporary workspace management

Example usage in plugin tests:

    from heldtospec.testing import (
        create_sample_dataframe,
        create_temp_config,
        assert_metric_result,
    )

    def test_my_custom_metric():
        df = create_sample_dataframe(rows=100, nulls=0.1)
        result = my_metric(df)
        assert_metric_result(result, expected_value=42.0)
"""

from .assertions import *  # noqa: F401, F403
from .fixtures import *  # noqa: F401, F403
from .generators import *  # noqa: F401, F403
from .helpers import *  # noqa: F401, F403

__all__ = [
    # Fixtures
    "create_sample_dataframe",
    "create_temp_csv",
    "create_temp_json",
    "create_temp_parquet",
    "create_temp_config",
    "temp_workspace",
    # Assertions
    "assert_metric_result",
    "assert_validation_passed",
    "assert_validation_failed",
    "assert_no_errors",
    "assert_dataframe_equals",
    # Generators
    "generate_numeric_column",
    "generate_string_column",
    "generate_date_column",
    "generate_categorical_column",
    "generate_null_column",
    "generate_dataframe_with_nulls",
    # Helpers
    "register_test_metric",
    "unregister_test_metric",
    "mock_data_source",
    "mock_output_target",
    "TestMetricBuilder",
]
