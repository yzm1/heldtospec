"""
Integration test for star schema cross-table validation.

Tests multi-table referential integrity in a retail data warehouse scenario.
"""

import sys
import tempfile
from pathlib import Path

import polars as pl
import pytest

# Add src/metrics to Python path so metrics can be discovered
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from quivra.cli.main import load_configs_from_paths, run_pipeline
from quivra.metric_loader import discover_and_load_all_metrics


@pytest.fixture
def star_schema_data(tmp_path):
    """
    Create a complete star schema with fact and dimension tables.

    Star Schema Structure:
    - Fact: sales (transaction records)
    - Dims: customers, products, stores, dates, promotions

    Includes intentional FK violations for testing:
    - 2 orphan customer_ids (customers deleted or never existed)
    - 1 orphan product_id (product discontinued)
    - 1 orphan store_id (store closed)
    - Valid date and promotion references
    """
    # Dimension: customers
    customers = pl.DataFrame(
        {
            "customer_id": [100, 101, 102, 103, 104, 105, 106],
            "name": [
                "Alice Smith",
                "Bob Jones",
                "Carol White",
                "Dave Brown",
                "Eve Davis",
                "Frank Miller",
                "Grace Wilson",
            ],
            "segment": [
                "Premium",
                "Standard",
                "Premium",
                "Standard",
                "Premium",
                "Standard",
                "Premium",
            ],
            "join_date": [
                "2020-01-15",
                "2020-03-22",
                "2019-11-10",
                "2021-05-01",
                "2020-07-18",
                "2021-02-14",
                "2019-08-30",
            ],
        }
    )
    customers_path = tmp_path / "customers.csv"
    customers.write_csv(customers_path)

    # Dimension: products
    products = pl.DataFrame(
        {
            "product_id": ["P001", "P002", "P003", "P004", "P005", "P006", "P007"],
            "product_name": [
                "Laptop",
                "Mouse",
                "Keyboard",
                "Monitor",
                "Webcam",
                "Headset",
                "USB Cable",
            ],
            "category": [
                "Electronics",
                "Accessories",
                "Accessories",
                "Electronics",
                "Electronics",
                "Accessories",
                "Accessories",
            ],
            "unit_price": [999.99, 29.99, 79.99, 299.99, 89.99, 149.99, 12.99],
        }
    )
    products_path = tmp_path / "products.csv"
    products.write_csv(products_path)

    # Dimension: stores
    stores = pl.DataFrame(
        {
            "store_id": [201, 202, 203, 204, 205],
            "store_name": [
                "Downtown",
                "Eastside",
                "Westside",
                "North Mall",
                "South Plaza",
            ],
            "region": ["Central", "East", "West", "North", "South"],
            "opened_date": [
                "2015-03-01",
                "2018-06-15",
                "2017-09-20",
                "2016-11-05",
                "2019-01-10",
            ],
        }
    )
    stores_path = tmp_path / "stores.csv"
    stores.write_csv(stores_path)

    # Dimension: dates (simplified - normally would be full calendar)
    dates = pl.DataFrame(
        {
            "date_id": [
                20240101,
                20240102,
                20240103,
                20240104,
                20240105,
                20240106,
                20240107,
                20240108,
                20240109,
                20240110,
            ],
            "date": [
                "2024-01-01",
                "2024-01-02",
                "2024-01-03",
                "2024-01-04",
                "2024-01-05",
                "2024-01-06",
                "2024-01-07",
                "2024-01-08",
                "2024-01-09",
                "2024-01-10",
            ],
            "day_of_week": [
                "Monday",
                "Tuesday",
                "Wednesday",
                "Thursday",
                "Friday",
                "Saturday",
                "Sunday",
                "Monday",
                "Tuesday",
                "Wednesday",
            ],
            "is_weekend": [
                False,
                False,
                False,
                False,
                False,
                True,
                True,
                False,
                False,
                False,
            ],
        }
    )
    dates_path = tmp_path / "dates.csv"
    dates.write_csv(dates_path)

    # Dimension: promotions
    promotions = pl.DataFrame(
        {
            "promo_id": [301, 302, 303, 304, 305],
            "promo_name": [
                "New Year Sale",
                "Mid-Winter Clearance",
                "Weekend Special",
                "Flash Sale",
                "Buy 2 Get 1",
            ],
            "discount_pct": [20.0, 30.0, 15.0, 25.0, 33.0],
            "start_date": [
                "2024-01-01",
                "2024-01-05",
                "2024-01-06",
                "2024-01-08",
                "2024-01-09",
            ],
        }
    )
    promotions_path = tmp_path / "promotions.csv"
    promotions.write_csv(promotions_path)

    # Fact: sales
    # Includes intentional FK violations:
    # - customer_id 999, 888 (orphans - not in customers)
    # - product_id P999 (orphan - not in products)
    # - store_id 999 (orphan - not in stores)
    # - All date_ids and promo_ids are valid
    sales = pl.DataFrame(
        {
            "sale_id": [
                1001,
                1002,
                1003,
                1004,
                1005,
                1006,
                1007,
                1008,
                1009,
                1010,
                1011,
                1012,
                1013,
                1014,
                1015,
            ],
            "customer_id": [
                100,
                101,
                102,
                999,
                103,
                104,
                888,
                105,  # 999, 888 are orphans
                106,
                100,
                101,
                102,
                103,
                104,
                105,
            ],
            "product_id": [
                "P001",
                "P002",
                "P003",
                "P001",
                "P999",
                "P004",  # P999 is orphan
                "P005",
                "P006",
                "P007",
                "P002",
                "P003",
                "P004",
                "P005",
                "P006",
                "P001",
            ],
            "store_id": [
                201,
                202,
                203,
                201,
                202,
                999,
                204,
                205,  # 999 is orphan
                201,
                202,
                203,
                204,
                205,
                201,
                202,
            ],
            "date_id": [
                20240101,
                20240102,
                20240103,
                20240104,
                20240105,
                20240106,
                20240107,
                20240108,
                20240109,
                20240110,
                20240101,
                20240102,
                20240103,
                20240104,
                20240105,
            ],
            "promo_id": [
                301,
                302,
                None,
                301,
                302,
                303,
                304,
                305,
                None,
                301,
                302,
                None,
                303,
                304,
                305,
            ],  # Some nulls (no promo)
            "quantity": [1, 2, 1, 1, 3, 1, 2, 1, 5, 1, 1, 2, 1, 1, 1],
            "total_amount": [
                999.99,
                59.98,
                79.99,
                999.99,
                269.97,
                299.99,
                179.98,
                149.99,
                64.95,
                29.99,
                79.99,
                599.98,
                89.99,
                149.99,
                999.99,
            ],
        }
    )
    sales_path = tmp_path / "sales.csv"
    sales.write_csv(sales_path)

    return {
        "customers_path": str(customers_path),
        "products_path": str(products_path),
        "stores_path": str(stores_path),
        "dates_path": str(dates_path),
        "promotions_path": str(promotions_path),
        "sales_path": str(sales_path),
        # Expected orphan counts for validation
        "expected_orphan_customers": 2,  # customer_ids: 999, 888
        "expected_orphan_products": 1,  # product_id: P999
        "expected_orphan_stores": 1,  # store_id: 999
        "expected_orphan_dates": 0,  # All valid
        "expected_orphan_promos": 0,  # All valid (nulls are OK)
    }


def test_star_schema_referential_integrity(tmp_path, star_schema_data):
    """
    Test referential integrity across all dimension tables in a star schema.

    Validates:
    - Customer FK: should find 2 orphans (999, 888)
    - Product FK: should find 1 orphan (P999)
    - Store FK: should find 1 orphan (999)
    - Date FK: should find 0 orphans (all valid)
    - Promotion FK: nulls are allowed, no orphans
    """
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {star_schema_data["customers_path"]}
  
  - name: products
    files:
      - alias: products
        path: {star_schema_data["products_path"]}
  
  - name: stores
    files:
      - alias: stores
        path: {star_schema_data["stores_path"]}
  
  - name: dates
    files:
      - alias: dates
        path: {star_schema_data["dates_path"]}
  
  - name: promotions
    files:
      - alias: promotions
        path: {star_schema_data["promotions_path"]}
  
  - name: facts
    files:
      - alias: sales
        path: {star_schema_data["sales_path"]}

analysis_tasks:
  - name: validate_customer_fk
    dataset: facts
    scope: each_column
    
    references:
      dim_customers: customers
    
    column_metrics:
      - cols: [customer_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
  
  - name: validate_product_fk
    dataset: facts
    scope: each_column
    
    references:
      dim_products: products
    
    column_metrics:
      - cols: [product_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: product_id
              parent: dim_products
              parent_column: product_id
  
  - name: validate_store_fk
    dataset: facts
    scope: each_column
    
    references:
      dim_stores: stores
    
    column_metrics:
      - cols: [store_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: store_id
              parent: dim_stores
              parent_column: store_id
  
  - name: validate_date_fk
    dataset: facts
    scope: each_column
    
    references:
      dim_dates: dates
    
    column_metrics:
      - cols: [date_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: date_id
              parent: dim_dates
              parent_column: date_id
  
  - name: validate_promo_fk
    dataset: facts
    scope: each_column
    
    references:
      dim_promos: promotions
    
    column_metrics:
      - cols: [promo_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: promo_id
              parent: dim_promos
              parent_column: promo_id
"""
    config_path = tmp_path / "star_schema_config.yaml"
    config_path.write_text(config_yaml)

    # Load and run pipeline
    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics(current_config=config)
    results_df, exit_code, _ = run_pipeline(config)

    # Verify all checks ran
    assert len(results_df) == 5, "Should have 5 referential integrity checks"

    # Extract results for each FK check
    customer_result = results_df.filter(
        (pl.col("analysis_task") == "validate_customer_fk")
        & (pl.col("metric") == "referential_integrity")
    )
    product_result = results_df.filter(
        (pl.col("analysis_task") == "validate_product_fk")
        & (pl.col("metric") == "referential_integrity")
    )
    store_result = results_df.filter(
        (pl.col("analysis_task") == "validate_store_fk")
        & (pl.col("metric") == "referential_integrity")
    )
    date_result = results_df.filter(
        (pl.col("analysis_task") == "validate_date_fk")
        & (pl.col("metric") == "referential_integrity")
    )
    promo_result = results_df.filter(
        (pl.col("analysis_task") == "validate_promo_fk")
        & (pl.col("metric") == "referential_integrity")
    )

    # Verify referential integrity percentages (returned as ratios 0-1)
    # Customer FK: 13 valid out of 15 = 0.8667 ratio
    customer_integrity = float(customer_result["value"][0])
    assert 0.86 < customer_integrity < 0.87, (
        f"Expected ~0.8667 customer integrity, got {customer_integrity}"
    )

    # Product FK: 14 valid out of 15 = 0.9333 ratio
    product_integrity = float(product_result["value"][0])
    assert 0.93 < product_integrity < 0.94, (
        f"Expected ~0.9333 product integrity, got {product_integrity}"
    )

    # Store FK: 14 valid out of 15 = 0.9333 ratio
    store_integrity = float(store_result["value"][0])
    assert 0.93 < store_integrity < 0.94, (
        f"Expected ~0.9333 store integrity, got {store_integrity}"
    )

    # Date FK: 15 valid out of 15 = 1.0 ratio
    date_integrity = float(date_result["value"][0])
    assert date_integrity == 1.0, f"Expected 1.0 date integrity, got {date_integrity}"

    # Promo FK: nulls are allowed, should be 1.0 for non-null values
    promo_integrity = float(promo_result["value"][0])
    assert promo_integrity == 1.0, (
        f"Expected 1.0 promo integrity (nulls allowed), got {promo_integrity}"
    )


def test_star_schema_orphan_detection(tmp_path, star_schema_data):
    """
    Test orphan count and orphan rows metrics for star schema.

    Validates specific orphan records can be identified and counted.
    """
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {star_schema_data["customers_path"]}
  
  - name: products
    files:
      - alias: products
        path: {star_schema_data["products_path"]}
  
  - name: stores
    files:
      - alias: stores
        path: {star_schema_data["stores_path"]}
  
  - name: facts
    files:
      - alias: sales
        path: {star_schema_data["sales_path"]}

analysis_tasks:
  - name: find_customer_orphans
    dataset: facts
    scope: each_column
    
    references:
      dim_customers: customers
    
    column_metrics:
      - cols: [customer_id]
        metrics:
          - name: orphan_count
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
          
          - name: orphan_rows
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
              sample_size: 10
  
  - name: find_product_orphans
    dataset: facts
    scope: each_column
    
    references:
      dim_products: products
    
    column_metrics:
      - cols: [product_id]
        metrics:
          - name: orphan_count
            parameters:
              column: product_id
              parent: dim_products
              parent_column: product_id
  
  - name: find_store_orphans
    dataset: facts
    scope: each_column
    
    references:
      dim_stores: stores
    
    column_metrics:
      - cols: [store_id]
        metrics:
          - name: orphan_count
            parameters:
              column: store_id
              parent: dim_stores
              parent_column: store_id
"""
    config_path = tmp_path / "orphan_config.yaml"
    config_path.write_text(config_yaml)

    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics(current_config=config)
    results_df, exit_code = run_pipeline(config)

    # Verify orphan counts match expected
    customer_orphan_count = int(
        results_df.filter(
            (pl.col("analysis_task") == "find_customer_orphans")
            & (pl.col("metric") == "orphan_count")
        )["value"][0]
    )

    product_orphan_count = int(
        results_df.filter(
            (pl.col("analysis_task") == "find_product_orphans")
            & (pl.col("metric") == "orphan_count")
        )["value"][0]
    )

    store_orphan_count = int(
        results_df.filter(
            (pl.col("analysis_task") == "find_store_orphans")
            & (pl.col("metric") == "orphan_count")
        )["value"][0]
    )

    assert customer_orphan_count == star_schema_data["expected_orphan_customers"], (
        f"Expected {star_schema_data['expected_orphan_customers']} customer orphans, got {customer_orphan_count}"
    )

    assert product_orphan_count == star_schema_data["expected_orphan_products"], (
        f"Expected {star_schema_data['expected_orphan_products']} product orphans, got {product_orphan_count}"
    )

    assert store_orphan_count == star_schema_data["expected_orphan_stores"], (
        f"Expected {star_schema_data['expected_orphan_stores']} store orphans, got {store_orphan_count}"
    )

    # Verify orphan_rows returns data
    orphan_rows_result = results_df.filter(
        (pl.col("analysis_task") == "find_customer_orphans")
        & (pl.col("metric") == "orphan_rows")
    )
    assert len(orphan_rows_result) == 1
    orphan_details = orphan_rows_result["details"][0]
    # Details should contain the orphan customer_ids: 999 and 888
    # Convert the dict to a string to check for orphan IDs
    orphan_details_str = str(orphan_details)
    assert "999" in orphan_details_str or "888" in orphan_details_str


def test_star_schema_lookup_coverage(tmp_path, star_schema_data):
    """
    Test lookup coverage metric - what % of dimension values are used.

    Validates dimension utilization from fact table perspective.
    """
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {star_schema_data["customers_path"]}
  
  - name: products
    files:
      - alias: products
        path: {star_schema_data["products_path"]}
  
  - name: facts
    files:
      - alias: sales
        path: {star_schema_data["sales_path"]}

analysis_tasks:
  - name: customer_coverage
    dataset: facts
    scope: each_column
    
    references:
      dim_customers: customers
    
    column_metrics:
      - cols: [customer_id]
        metrics:
          - name: lookup_coverage
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
  
  - name: product_coverage
    dataset: facts
    scope: each_column
    
    references:
      dim_products: products
    
    column_metrics:
      - cols: [product_id]
        metrics:
          - name: lookup_coverage
            parameters:
              column: product_id
              parent: dim_products
              parent_column: product_id
"""
    config_path = tmp_path / "coverage_config.yaml"
    config_path.write_text(config_yaml)

    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics(current_config=config)
    results_df, exit_code = run_pipeline(config)

    # Customer coverage: 7 customers in dim, all 7 used in sales (100%)
    customer_coverage = float(
        results_df.filter(
            (pl.col("analysis_task") == "customer_coverage")
            & (pl.col("metric") == "lookup_coverage")
        )["value"][0]
    )

    assert customer_coverage == 1.0, (
        f"Expected 1.0 (100%) customer coverage, got {customer_coverage}"
    )

    # Product coverage: 5 products in dim, all 5 used in sales (100%)
    product_coverage = float(
        results_df.filter(
            (pl.col("analysis_task") == "product_coverage")
            & (pl.col("metric") == "lookup_coverage")
        )["value"][0]
    )

    assert product_coverage == 1.0, (
        f"Expected 1.0 (100%) product coverage, got {product_coverage}"
    )


def test_star_schema_all_metrics_combined(tmp_path, star_schema_data):
    """
    Test running all cross-table metrics together on star schema.

    Comprehensive validation with multiple metrics per FK relationship.
    """
    config_yaml = f"""
data_sources:
  - name: customers
    files:
      - alias: customers
        path: {star_schema_data["customers_path"]}
  
  - name: products
    files:
      - alias: products
        path: {star_schema_data["products_path"]}
  
  - name: stores
    files:
      - alias: stores
        path: {star_schema_data["stores_path"]}
  
  - name: dates
    files:
      - alias: dates
        path: {star_schema_data["dates_path"]}
  
  - name: promotions
    files:
      - alias: promotions
        path: {star_schema_data["promotions_path"]}
  
  - name: facts
    files:
      - alias: sales
        path: {star_schema_data["sales_path"]}

analysis_tasks:
  - name: comprehensive_validation
    dataset: facts
    scope: each_column
    
    references:
      dim_customers: customers
      dim_products: products
      dim_stores: stores
      dim_dates: dates
      dim_promos: promotions
    
    column_metrics:
      # Customer FK metrics
      - cols: [customer_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
          - name: orphan_count
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
          - name: lookup_coverage
            parameters:
              column: customer_id
              parent: dim_customers
              parent_column: customer_id
      
      # Product FK metrics
      - cols: [product_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: product_id
              parent: dim_products
              parent_column: product_id
          - name: orphan_count
            parameters:
              column: product_id
              parent: dim_products
              parent_column: product_id
      
      # Store FK metrics
      - cols: [store_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: store_id
              parent: dim_stores
              parent_column: store_id
          - name: orphan_count
            parameters:
              column: store_id
              parent: dim_stores
              parent_column: store_id
      
      # Date FK - should be 100% valid
      - cols: [date_id]
        metrics:
          - name: referential_integrity
            parameters:
              column: date_id
              parent: dim_dates
              parent_column: date_id
      
      # Also track basic column metrics
      - cols: [customer_id, product_id, store_id, date_id, promo_id]
        metrics:
          - column_null_percentage
"""
    config_path = tmp_path / "comprehensive_config.yaml"
    config_path.write_text(config_yaml)

    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics(current_config=config)
    results_df, exit_code = run_pipeline(config)

    # Should have many results from comprehensive validation
    assert len(results_df) >= 9, (
        f"Expected at least 9 metric results, got {len(results_df)}"
    )

    # Verify all referential integrity checks ran
    integrity_results = results_df.filter(pl.col("metric") == "referential_integrity")
    assert len(integrity_results) == 4, "Should have 4 referential_integrity results"

    # Verify all orphan count checks ran
    orphan_results = results_df.filter(pl.col("metric") == "orphan_count")
    assert len(orphan_results) == 3, "Should have 3 orphan_count results"

    # Verify basic column metrics ran
    null_pct_results = results_df.filter(pl.col("metric") == "column_null_percentage")
    assert len(null_pct_results) >= 1, (
        "Should have at least 1 column_null_percentage result"
    )

    # Exit code should be 0 (success - no thresholds violated)
    assert exit_code == 0, f"Expected exit code 0, got {exit_code}"


def test_star_schema_null_foreign_keys(tmp_path, star_schema_data):
    """
    Test handling of NULL values in foreign key columns.

    Validates that null FKs are treated appropriately:
    - Not counted as orphans (nulls are allowed)
    - Properly excluded from referential integrity checks
    """
    config_yaml = f"""
data_sources:
  - name: promotions
    files:
      - alias: promotions
        path: {star_schema_data["promotions_path"]}
  
  - name: facts
    files:
      - alias: sales
        path: {star_schema_data["sales_path"]}

analysis_tasks:
  - name: validate_promo_with_nulls
    dataset: facts
    scope: each_column
    
    references:
      dim_promos: promotions
    
    column_metrics:
      - cols: [promo_id]
        metrics:
          # Standard FK validation - nulls should be ignored
          - name: referential_integrity
            parameters:
              column: promo_id
              parent: dim_promos
              parent_column: promo_id
          
          # Explicit null rate check using standard column metric
          - column_null_percentage
"""
    config_path = tmp_path / "null_fk_config.yaml"
    config_path.write_text(config_yaml)

    config = load_configs_from_paths([config_path])
    discover_and_load_all_metrics(current_config=config)
    results_df, exit_code = run_pipeline(config)

    # Promo FK should be 100% valid (nulls are allowed, no orphans)
    promo_integrity = float(
        results_df.filter(pl.col("metric") == "referential_integrity")["value"][0]
    )
    assert promo_integrity == 1.0, (
        f"Expected 1.0 (100%) promo integrity with nulls allowed, got {promo_integrity}"
    )

    # Check null rate is correctly calculated
    # Sales has 15 rows, 3 have null promo_id = 20% (returned as 20.0)
    null_rate = float(
        results_df.filter(pl.col("metric") == "column_null_percentage")["value"][0]
    )
    # column_null_percentage returns percentage (0-100), not ratio
    assert 19.0 < null_rate < 21.0, f"Expected ~20.0% null rate, got {null_rate}"
