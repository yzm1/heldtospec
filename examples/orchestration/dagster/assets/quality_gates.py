"""
Multi-stage data quality pipeline with multiple validation checkpoints.

This example demonstrates advanced patterns:
- Multiple validation gates (source and output validation)
- Asset dependencies forming a quality-controlled pipeline
- Validation failures at any stage prevent downstream execution
- Comprehensive metadata tracking throughout the pipeline
"""

import logging
from pathlib import Path

from dagster import AssetExecutionContext, MetadataValue, asset

logger = logging.getLogger(__name__)


@asset
def raw_customers(context: AssetExecutionContext) -> dict:
    """
    Raw customer data from source system.

    Represents data freshly extracted from the source (CRM, database, etc.)
    before any validation or transformation.
    """
    data_path = Path(__file__).parent.parent / "data" / "customers.csv"
    context.log.info(f"Extracting raw customer data from: {data_path}")

    # Simulate extraction metadata
    row_count = 500  # In production, count actual rows
    context.add_output_metadata(
        {
            "source_path": MetadataValue.path(str(data_path)),
            "format": "csv",
            "estimated_rows": row_count,
        }
    )

    return {
        "path": str(data_path),
        "format": "csv",
        "row_count": row_count,
        "stage": "raw",
    }


@asset
def source_validated_customers(
    context: AssetExecutionContext, raw_customers: dict
) -> dict:
    """
    Validate raw source data before transformation.

    This is the first quality gate: we check if the source data meets
    baseline requirements before investing time in transformation.
    If source data is bad, fail fast.
    """
    from quivra import validate

    config_path = Path(__file__).parent.parent / "config" / "customers_validation.yaml"
    context.log.info(f"[GATE 1] Validating source data with: {config_path}")

    try:
        results = validate(str(config_path))

        # Log validation results
        context.log.info(
            f"[GATE 1] Source validation: {'PASSED' if results.passed else 'FAILED'}"
        )
        context.log.info(f"[GATE 1] Tasks executed: {len(results.tasks)}")

        # Log individual task results
        for task in results.tasks:
            status = "✓" if task.passed else "✗"
            context.log.info(f"[GATE 1]   {status} {task.name}")

        # Attach metadata
        context.add_output_metadata(
            {
                "validation_gate": "source",
                "validation_passed": results.passed,
                "total_tasks": len(results.tasks),
                "passed_tasks": sum(1 for t in results.tasks if t.passed),
                "failed_tasks": sum(1 for t in results.tasks if not t.passed),
                "source_path": MetadataValue.path(raw_customers["path"]),
            }
        )

        # Fail if validation didn't pass
        if not results.passed:
            failed_tasks = [t for t in results.tasks if not t.passed]
            error_msg = (
                f"[GATE 1] Source validation failed: {len(failed_tasks)} task(s)"
            )
            context.log.error(error_msg)
            for task in failed_tasks:
                context.log.error(f"  - {task.name}: {task.error}")
            raise ValueError(error_msg)

        context.log.info("[GATE 1] Source quality checks passed ✓")

        return {
            "status": "source_validated",
            "data_path": raw_customers["path"],
            "validation_gate": "source",
            "row_count": raw_customers["row_count"],
        }

    except Exception as e:
        context.log.error(f"[GATE 1] Validation error: {str(e)}")
        raise


@asset
def transformed_customers(
    context: AssetExecutionContext, source_validated_customers: dict
) -> dict:
    """
    Transform and enrich customer data.

    This asset only runs if source validation passed. It applies business logic:
    - Data cleaning and normalization
    - Derived columns
    - Enrichment from other sources
    - Aggregations
    """
    context.log.info("Transforming validated customer data...")
    context.log.info(f"Input: {source_validated_customers['data_path']}")

    # Simulate transformation
    # In production, this would use Polars/pandas/Spark for actual transformations
    input_rows = source_validated_customers["row_count"]
    output_rows = input_rows  # Assuming 1:1 transformation

    # Apply business rules (simulated)
    transformations_applied = [
        "Normalized email addresses",
        "Calculated customer_lifetime_value",
        "Added region dimension",
        "Enriched with demographics",
    ]

    context.log.info(f"Applied {len(transformations_applied)} transformations:")
    for transformation in transformations_applied:
        context.log.info(f"  - {transformation}")

    # Attach transformation metadata
    context.add_output_metadata(
        {
            "input_rows": input_rows,
            "output_rows": output_rows,
            "transformations_count": len(transformations_applied),
            "transformations": MetadataValue.md(
                "\n".join([f"- {t}" for t in transformations_applied])
            ),
        }
    )

    context.log.info(f"Transformation complete: {output_rows} rows")

    return {
        "status": "transformed",
        "data_path": "temp/transformed_customers.parquet",  # Example path
        "row_count": output_rows,
        "stage": "transformed",
    }


@asset
def output_validated_customers(
    context: AssetExecutionContext, transformed_customers: dict
) -> dict:
    """
    Validate transformed output data before loading.

    This is the second quality gate: we verify that transformations produced
    valid data that meets output requirements. Only proceed to load if this passes.
    """
    from quivra import validate

    # For this example, we'll use the orders validation config
    # In production, you'd have a separate output validation config
    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    context.log.info(f"[GATE 2] Validating transformed data with: {config_path}")

    try:
        results = validate(str(config_path))

        # Log validation results
        context.log.info(
            f"[GATE 2] Output validation: {'PASSED' if results.passed else 'FAILED'}"
        )
        context.log.info(f"[GATE 2] Tasks executed: {len(results.tasks)}")

        # Log individual task results
        for task in results.tasks:
            status = "✓" if task.passed else "✗"
            context.log.info(f"[GATE 2]   {status} {task.name}")

        # Attach metadata
        context.add_output_metadata(
            {
                "validation_gate": "output",
                "validation_passed": results.passed,
                "total_tasks": len(results.tasks),
                "passed_tasks": sum(1 for t in results.tasks if t.passed),
                "failed_tasks": sum(1 for t in results.tasks if not t.passed),
                "transformed_data_path": MetadataValue.path(
                    transformed_customers["data_path"]
                ),
                "row_count": transformed_customers["row_count"],
            }
        )

        # Fail if validation didn't pass
        if not results.passed:
            failed_tasks = [t for t in results.tasks if not t.passed]
            error_msg = (
                f"[GATE 2] Output validation failed: {len(failed_tasks)} task(s)"
            )
            context.log.error(error_msg)
            for task in failed_tasks:
                context.log.error(f"  - {task.name}: {task.error}")
            raise ValueError(error_msg)

        context.log.info("[GATE 2] Output quality checks passed ✓")

        return {
            "status": "output_validated",
            "data_path": transformed_customers["data_path"],
            "validation_gate": "output",
            "row_count": transformed_customers["row_count"],
        }

    except Exception as e:
        context.log.error(f"[GATE 2] Validation error: {str(e)}")
        raise


@asset
def loaded_customers(
    context: AssetExecutionContext, output_validated_customers: dict
) -> dict:
    """
    Load validated and transformed data to target system.

    This is the final asset: data is written to the target (database, data warehouse,
    data lake) only after passing both quality gates.
    """
    context.log.info("Loading validated customer data to target...")
    context.log.info(f"Source: {output_validated_customers['data_path']}")

    # Simulate loading
    target_table = "dwh.customers_dimension"
    rows_loaded = output_validated_customers["row_count"]

    context.log.info(f"Writing {rows_loaded} rows to {target_table}")

    # In production, this would write to actual database/warehouse
    # Using Polars, SQLAlchemy, or database-specific clients

    # Attach load metadata
    context.add_output_metadata(
        {
            "target_table": target_table,
            "rows_loaded": rows_loaded,
            "load_method": "upsert",
            "source_path": MetadataValue.path(output_validated_customers["data_path"]),
            "validation_status": output_validated_customers["status"],
        }
    )

    context.log.info(f"Successfully loaded {rows_loaded} rows to {target_table}")
    context.log.info(
        "Pipeline complete: Extract → Validate → Transform → Validate → Load ✓"
    )

    return {
        "status": "loaded",
        "target": target_table,
        "row_count": rows_loaded,
        "pipeline_stage": "complete",
    }
