"""Advanced Prefect flow with multiple validation checkpoints.

This flow demonstrates a production-ready pipeline with:
    - Source data validation (pre-transformation)
    - Output data validation (post-transformation)
    - Conditional execution based on validation results
    - Comprehensive logging and error handling
    
Pipeline:
    extract → validate_source → transform → validate_output → load
"""

from pathlib import Path
from typing import Any

from prefect import flow, get_run_logger, task
from prefect.artifacts import create_markdown_artifact

from quivra import validate


@task(name="extract_customers", retries=2)
def extract_customers(source_path: str) -> dict:
    """Extract customer data from source system."""
    logger = get_run_logger()
    logger.info(f"Extracting customer data from {source_path}")
    
    # Simulate extraction
    return {
        "source_path": source_path,
        "record_count": 5000,
        "extracted_at": "2024-01-10T12:00:00Z",
        "status": "extracted"
    }


@task(name="validate_source_data")
def validate_source_data(config_path: str, extract_result: dict) -> dict:
    """Validate source data before transformation.
    
    This early validation catches data quality issues at the source,
    preventing wasted computation on bad data.
    """
    logger = get_run_logger()
    logger.info("Running source data validation...")
    
    result = validate(config_path)
    
    # Log detailed results
    logger.info(f"Source validation: {'✓ PASSED' if result.passed else '✗ FAILED'}")
    logger.info(f"Metrics evaluated: {len(result.results)}")
    
    # Create Prefect artifact for validation results
    markdown = f"""# Source Data Validation

**Status**: {'✅ PASSED' if result.passed else '❌ FAILED'}  
**Metrics Evaluated**: {len(result.results)}  
**Violations**: {len(result.violations)}

## Summary
- Source: {extract_result['source_path']}
- Record Count: {extract_result['record_count']}
- Extracted At: {extract_result['extracted_at']}
"""
    
    if result.violations:
        markdown += "\n## Violations\n\n"
        for v in result.violations:
            markdown += f"- **{v['metric']}** ({v['column'] or 'table'}): {v['value']} violated {v['threshold_type']} {v['threshold']}\n"
    
    create_markdown_artifact(
        key="source-validation-report",
        markdown=markdown,
        description="Source data validation results"
    )
    
    if not result.passed:
        raise ValueError(
            f"Source data validation failed. Cannot proceed with bad data. "
            f"Found {len(result.violations)} violations."
        )
    
    return {
        "validation_passed": result.passed,
        "metric_count": len(result.results),
        "source_path": extract_result["source_path"]
    }


@task(name="transform_customers")
def transform_customers(validation_result: dict) -> dict:
    """Transform customer data (enrich, clean, normalize)."""
    logger = get_run_logger()
    logger.info("Transforming customer data...")
    
    # Simulate transformation
    return {
        "source_path": validation_result["source_path"],
        "transformed_path": "data/customers_transformed.csv",
        "record_count": 4950,  # Some records filtered
        "transformations_applied": [
            "normalized_addresses",
            "enriched_demographics",
            "deduplication"
        ],
        "status": "transformed"
    }


@task(name="validate_output_data")
def validate_output_data(config_path: str, transform_result: dict) -> dict:
    """Validate transformed data before loading.
    
    This ensures transformations produced valid output and no
    quality regressions were introduced.
    """
    logger = get_run_logger()
    logger.info("Running output data validation...")
    
    result = validate(config_path)
    
    # Log results
    logger.info(f"Output validation: {'✓ PASSED' if result.passed else '✗ FAILED'}")
    logger.info(f"Metrics evaluated: {len(result.results)}")
    
    # Create Prefect artifact
    markdown = f"""# Output Data Validation

**Status**: {'✅ PASSED' if result.passed else '❌ FAILED'}  
**Metrics Evaluated**: {len(result.results)}  
**Violations**: {len(result.violations)}

## Transformation Summary
- Input Records: {transform_result['record_count']} (after filtering)
- Transformations Applied:
"""
    
    for t in transform_result['transformations_applied']:
        markdown += f"  - {t}\n"
    
    if result.violations:
        markdown += "\n## Violations\n\n"
        for v in result.violations:
            markdown += f"- **{v['metric']}** ({v['column'] or 'table'}): {v['value']} violated {v['threshold_type']} {v['threshold']}\n"
    
    create_markdown_artifact(
        key="output-validation-report",
        markdown=markdown,
        description="Output data validation results"
    )
    
    if not result.passed:
        raise ValueError(
            f"Output data validation failed. Transformed data does not meet quality standards. "
            f"Found {len(result.violations)} violations."
        )
    
    return {
        "validation_passed": result.passed,
        "metric_count": len(result.results),
        "transformed_path": transform_result["transformed_path"],
        "record_count": transform_result["record_count"]
    }


@task(name="load_customers")
def load_customers(validation_result: dict) -> dict:
    """Load validated customer data to target system."""
    logger = get_run_logger()
    logger.info(f"Loading {validation_result['record_count']} customers to target...")
    
    # Simulate loading
    return {
        "status": "loaded",
        "record_count": validation_result["record_count"],
        "destination": "data_warehouse.dim_customers",
        "loaded_at": "2024-01-10T12:30:00Z"
    }


@flow(name="Multi-Stage Validation Pipeline")
def multi_stage_validation_pipeline(
    source_path: str = "data/customers_raw.csv",
    source_validation_config: str = "config/source_validation.yaml",
    output_validation_config: str = "config/output_validation.yaml"
):
    """Advanced pipeline with multiple validation checkpoints.
    
    This pattern is recommended for production pipelines where you need:
    - Early detection of source data issues
    - Verification of transformation correctness
    - Comprehensive quality gates
    
    Args:
        source_path: Path to raw source data
        source_validation_config: Config for pre-transformation validation
        output_validation_config: Config for post-transformation validation
    """
    logger = get_run_logger()
    logger.info("Starting multi-stage validation pipeline")
    
    # Stage 1: Extract
    extract_result = extract_customers(source_path)
    
    # Stage 2: Validate Source (Quality Gate #1)
    source_validation = validate_source_data(source_validation_config, extract_result)
    
    # Stage 3: Transform
    transform_result = transform_customers(source_validation)
    
    # Stage 4: Validate Output (Quality Gate #2)
    output_validation = validate_output_data(output_validation_config, transform_result)
    
    # Stage 5: Load
    load_result = load_customers(output_validation)
    
    logger.info(f"Pipeline completed successfully: {load_result['status']}")
    logger.info(f"Loaded {load_result['record_count']} records to {load_result['destination']}")
    
    return load_result


if __name__ == "__main__":
    # Run the flow
    multi_stage_validation_pipeline()
