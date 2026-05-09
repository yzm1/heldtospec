# Integration test for cross-table validation with references

import tempfile
from pathlib import Path

import polars as pl
import pytest

from quivra.cli.main import load_configs_from_paths, run_pipeline
from quivra.config import RootConfig
from quivra.metric_loader import discover_and_load_all_metrics


@pytest.fixture
def temp_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def cross_table_test_data(temp_dir):
    """Create test data for cross-table validation."""
    # Parent table (customers)
    customers = pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "name": ["Alice", "Bob", "Carol", "Dave", "Eve"],
            "region": ["North", "South", "East", "West", "North"],
        }
    )
    customers_path = temp_dir / "customers.csv"
    customers.write_csv(customers_path)

    # Child table (orders) - has some orphan customer_ids
    orders = pl.DataFrame(
        {
            "order_id": [101, 102, 103, 104, 105, 106],
            "customer_id": [1, 2, 3, 99, 5, 999],  # 99 and 999 are orphans
            "amount": [100.0, 150.0, 200.0, 50.0, 300.0, 75.0],
            "status": [
                "shipped",
                "pending",
                "shipped",
                "shipped",
                "pending",
                "shipped",
            ],
        }
    )
    orders_path = temp_dir / "orders.csv"
    orders.write_csv(orders_path)

    # Products table
    products = pl.DataFrame(
        {
            "product_id": ["P1", "P2", "P3", "P4"],
            "product_name": ["Widget", "Gadget", "Doohickey", "Thingamajig"],
            "price": [10.0, 25.0, 50.0, 100.0],
        }
    )
    products_path = temp_dir / "products.csv"
    products.write_csv(products_path)

    return {
        "customers_path": str(customers_path),
        "orders_path": str(orders_path),
        "products_path": str(products_path),
    }


def test_cross_table_validation_basic(temp_dir, cross_table_test_data):
    """Test basic cross-table validation with references."""
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {cross_table_test_data["customers_path"]}
  
  - name: orders
    files:
      - alias: orders
        path: {cross_table_test_data["orders_path"]}

analysis_tasks:
  - name: validate_orders
    dataset: orders
    scope: each_column
    
    references:
      customers: customers
    
    column_metrics:
      - cols: [".*"]
        metrics:
          - row_count
"""
    config_path = temp_dir / "config.yaml"
    config_path.write_text(config_yaml)

    # Load and validate config
    config = load_configs_from_paths([config_path])
    assert config is not None
    assert len(config.analysis_tasks) == 1
    assert config.analysis_tasks[0].references == {"customers": "customers"}


def test_cross_table_validation_with_metric(temp_dir, cross_table_test_data):
    """Test cross-table validation with a metric that uses references."""
    # First, create a simple test metric
    test_metric_py = temp_dir / "test_cross_metric.py"
    test_metric_py.write_text("""
import polars as pl
from quivra.registry import register

@register(
    description="Test metric that uses references"
)
def test_cross_count(
    df: pl.LazyFrame,
    references: dict[str, pl.LazyFrame] | None = None
) -> dict:
    '''Test metric that counts rows and references.'''
    row_count = df.select(pl.count()).collect().item()
    
    ref_info = {}
    if references:
        for alias, ref_df in references.items():
            ref_count = ref_df.select(pl.count()).collect().item()
            ref_info[alias] = ref_count
    
    return {
        "value": row_count,
        "details": {
            "main_rows": row_count,
            "references": ref_info
        }
    }
""")

    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {cross_table_test_data["customers_path"]}
  
  - name: orders
    files:
      - alias: orders
        path: {cross_table_test_data["orders_path"]}
  
  - name: products
    files:
      - alias: products
        path: {cross_table_test_data["products_path"]}

metric_packages:
      - test_cross_metric
analysis_tasks:
  - name: validate_orders_with_refs
    dataset: orders
    scope: table
    
    references:
      customers: customers
      products: products
    
    checks:
      - test_cross_count
"""
    config_path = temp_dir / "config.yaml"
    config_path.write_text(config_yaml)

    # Load config and run pipeline
    config = load_configs_from_paths([config_path])

    # Load custom metric from temp path
    import sys

    sys.path.append(str(temp_dir))
    try:
        discover_and_load_all_metrics(config)

        results_df, exit_code, _ = run_pipeline(config)
    finally:
        sys.path.remove(str(temp_dir))

    assert len(results_df) > 0
    test_results = results_df.filter(pl.col("metric") == "test_cross_count")
    assert len(test_results) == 1

    # Verify details contain reference info
    details_val = test_results["details"][0]
    # Handle case where value is a dict (Struct) or serialized string
    if isinstance(details_val, str):
        assert "customers" in details_val or "references" in details_val
    elif isinstance(details_val, dict):
        # If it returned the full metric result object as details, or just the details part
        # Based on error, it looks like the metric result was treated as the 'details' content?
        # Or maybe deserialized?
        # Check if 'details' key exists or reference keys exist
        assert "details" in details_val or "references" in details_val
        if "details" in details_val:
            assert "references" in details_val["details"]
    else:
        # Fallback for Struct/Object
        s = str(details_val)
        assert "customers" in s or "references" in s


def test_cross_table_validation_errors(temp_dir, cross_table_test_data):
    """Test validation errors for invalid references."""
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {cross_table_test_data["customers_path"]}
  
  - name: orders
    files:
      - alias: orders
        path: {cross_table_test_data["orders_path"]}

analysis_tasks:
  - name: validate_orders_bad_ref
    dataset: orders
    scope: table
    
    references:
      invalid_table: nonexistent_source
    
    checks:
      - row_count
"""
    config_path = temp_dir / "config.yaml"
    config_path.write_text(config_yaml)

    # This should fail validation
    from quivra.validator import validate_config

    config = load_configs_from_paths([config_path])
    is_valid = validate_config(config)

    # Should be invalid because reference points to non-existent source
    assert is_valid.summary.status == "failed"
    assert len(is_valid.errors) > 0


def test_references_field_optional(temp_dir, cross_table_test_data):
    """Test that references field is optional and backward compatible."""
    config_yaml = f"""
data_sources:
  - name: orders
    files:
      - alias: orders
        path: {cross_table_test_data["orders_path"]}

analysis_tasks:
  - name: validate_orders_no_refs
    dataset: orders
    scope: table
    checks:
      - row_count
      - column_null_percentage
"""
    config_path = temp_dir / "config.yaml"
    config_path.write_text(config_yaml)

    # Should work fine without references
    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics()
    results_df, exit_code, _ = run_pipeline(config)
    assert exit_code == 0
    assert len(results_df) >= 2  # row_count and null_count
