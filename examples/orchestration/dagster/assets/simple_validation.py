"""
Simple ETL pipeline with HeldToSpec validation gate.

This example demonstrates the basic pattern: validate data before processing.
If validation fails, downstream assets won't materialize.
"""

import logging
from pathlib import Path

from dagster import AssetExecutionContext, MetadataValue, asset

logger = logging.getLogger(__name__)


@asset
def raw_orders(context: AssetExecutionContext) -> dict:
    """
    Raw orders data from source system.

    In a real pipeline, this would read from a database, API, or data lake.
    For this example, we reference the CSV file in the data/ directory.
    """
    data_path = Path(__file__).parent.parent / "data" / "orders.csv"
    context.log.info(f"Raw orders data available at: {data_path}")

    # In production, you might return a DataFrame or database connection
    return {"path": str(data_path), "format": "csv"}


@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    """
    Validate orders data using HeldToSpec.

    This asset runs HeldToSpec validation and fails if data quality checks don't pass.
    Downstream assets (like processed_orders) only run if this succeeds.
    """
    from heldtospec import validate

    # Resolve config path relative to this file
    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    context.log.info(f"Running HeldToSpec validation with config: {config_path}")

    try:
        # Run validation
        results = validate(str(config_path))

        # Log summary
        context.log.info(
            f"Validation complete: {'PASSED' if results.passed else 'FAILED'}"
        )
        context.log.info(f"Metric results: {len(results.results)}")
        context.log.info(f"Threshold violations: {len(results.violations)}")

        # Attach validation results as metadata (visible in Dagster UI)
        context.add_output_metadata(
            {
                "validation_passed": results.passed,
                "metric_count": len(results.results),
                "violation_count": len(results.violations),
                "heldtospec_exit_code": results.exit_code,
                "raw_data_path": MetadataValue.path(raw_orders["path"]),
            }
        )

        # If validation failed, raise exception to prevent downstream execution
        if not results.passed:
            error_details = "\n".join(
                f"  - {v['metric']}[{v['column']}]: {v['value']}"
                for v in results.violations
            )
            error_msg = (
                f"Validation failed with {len(results.violations)} violation(s); "
                f"exit code {results.exit_code}\n"
                f"{error_details}"
            )
            context.log.error(error_msg)
            raise ValueError(error_msg)

        context.log.info("All quality checks passed ✓")

        return {
            "status": "validated",
            "data_path": raw_orders["path"],
            "validation_summary": {
                "passed": results.passed,
                "metric_count": len(results.results),
                "violation_count": len(results.violations),
            },
        }

    except Exception as e:
        context.log.error(f"Validation error: {str(e)}")
        raise


@asset
def processed_orders(context: AssetExecutionContext, validated_orders: dict) -> dict:
    """
    Process validated orders data.

    This asset only runs if validation passed. In a real pipeline, this would:
    - Transform data according to business rules
    - Enrich with additional information
    - Aggregate or summarize
    - Write to target system
    """
    context.log.info("Processing validated orders...")
    context.log.info(f"Input data: {validated_orders['data_path']}")

    # Simulate processing
    processed_count = 1000  # In real scenario, this would be actual row count

    # Attach processing metadata
    context.add_output_metadata(
        {
            "records_processed": processed_count,
            "validation_status": validated_orders["status"],
            "input_path": MetadataValue.path(validated_orders["data_path"]),
        }
    )

    context.log.info(f"Successfully processed {processed_count} orders")

    return {
        "status": "processed",
        "record_count": processed_count,
        "output_path": "output/processed_orders.parquet",  # Example output path
    }
