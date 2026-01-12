"""
Generate sample data for data lake multi-table validation example.
Creates dimension and fact tables for a simple retail scenario.
"""

from pathlib import Path

import polars as pl

# Create output directory
output_dir = Path("examples/cross-table/data")
output_dir.mkdir(parents=True, exist_ok=True)

# 1. Dimension: Customers
dim_customers = pl.DataFrame(
    {
        "customer_id": [f"C{i:04d}" for i in range(1, 101)],  # 100 customers
        "customer_name": [f"Customer {i}" for i in range(1, 101)],
        "segment": ["Retail"] * 60 + ["Enterprise"] * 30 + ["SMB"] * 10,
        "country": ["US"] * 70 + ["CA"] * 20 + ["UK"] * 10,
    }
)
dim_customers.write_parquet(output_dir / "dim_customers.parquet")
print(f"Created dim_customers.parquet: {len(dim_customers)} rows")

# 2. Dimension: Products
dim_products = pl.DataFrame(
    {
        "product_id": [f"P{i:04d}" for i in range(1, 51)],  # 50 products
        "product_name": [f"Product {i}" for i in range(1, 51)],
        "category": ["Electronics"] * 15
        + ["Clothing"] * 15
        + ["Home"] * 10
        + ["Sports"] * 10,
        "price": [round(10 + i * 5.5, 2) for i in range(1, 51)],
    }
)
dim_products.write_parquet(output_dir / "dim_products.parquet")
print(f"Created dim_products.parquet: {len(dim_products)} rows")

# 3. Dimension: Stores
dim_stores = pl.DataFrame(
    {
        "store_id": [f"S{i:03d}" for i in range(1, 21)],  # 20 stores
        "store_name": [f"Store {i}" for i in range(1, 21)],
        "region": ["North"] * 5 + ["South"] * 5 + ["East"] * 5 + ["West"] * 5,
        "opened_date": ["2020-01-01"] * 10 + ["2021-01-01"] * 10,
    }
)
dim_stores.write_parquet(output_dir / "dim_stores.parquet")
print(f"Created dim_stores.parquet: {len(dim_stores)} rows")

# 4. Fact: Sales (with some referential integrity issues for testing)
import random

random.seed(42)

# Generate 1000 sales transactions
customer_ids = [f"C{i:04d}" for i in range(1, 101)]
product_ids = [f"P{i:04d}" for i in range(1, 51)]
store_ids = [f"S{i:03d}" for i in range(1, 21)]

# Create sales data with some orphans
sales_data = {
    "sale_id": [],
    "customer_id": [],
    "product_id": [],
    "store_id": [],
    "quantity": [],
    "amount": [],
    "sale_date": [],
}

orphan_customer_count = 0
orphan_product_count = 0

for i in range(1, 1001):
    sales_data["sale_id"].append(f"SALE{i:06d}")

    # Add orphan customers in first 6 records
    if i <= 5:
        sales_data["customer_id"].append("C9999")
        orphan_customer_count += 1
    elif i == 6:
        sales_data["customer_id"].append("C9998")
        orphan_customer_count += 1
    else:
        sales_data["customer_id"].append(random.choice(customer_ids))

    # Add orphan products in first 3 records
    if i <= 3:
        sales_data["product_id"].append("P9999")
        orphan_product_count += 1
    else:
        sales_data["product_id"].append(random.choice(product_ids))

    sales_data["store_id"].append(random.choice(store_ids))
    sales_data["quantity"].append(random.randint(1, 10))
    sales_data["amount"].append(round(random.uniform(10, 500), 2))
    sales_data["sale_date"].append(
        f"2024-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}"
    )

fact_sales = pl.DataFrame(sales_data)
fact_sales.write_parquet(output_dir / "fact_sales.parquet")
print(f"Created fact_sales.parquet: {len(fact_sales)} rows")
print(f"  - Contains {orphan_customer_count} orphan customers")
print(f"  - Contains {orphan_product_count} orphan products")
