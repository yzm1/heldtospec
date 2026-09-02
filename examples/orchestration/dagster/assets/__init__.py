"""
Dagster assets for HeldToSpec data quality validation examples.
"""

from .quality_gates import (
    loaded_customers,
    output_validated_customers,
    raw_customers,
    source_validated_customers,
    transformed_customers,
)
from .simple_validation import processed_orders, raw_orders, validated_orders

__all__ = [
    # Simple validation example
    "raw_orders",
    "validated_orders",
    "processed_orders",
    # Quality gates example
    "raw_customers",
    "source_validated_customers",
    "transformed_customers",
    "output_validated_customers",
    "loaded_customers",
]
