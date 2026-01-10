"""Simple Prefect flow with Quivra validation.

This flow demonstrates a basic ETL pipeline with data quality validation:
    extract → transform → validate → load

The validation task acts as a quality gate - if validation fails,
the load task will not execute.
"""

from pathlib import Path

from prefect import flow, get_run_logger, task

# Import Quivra
from quivra import validate


@task(name="extract_data", retries=2)
def extract_data(source_path: str) -> dict:
    """Extract data from source (simulated)."""
    logger = get_run_logger()
    logger.info(f"Extracting data from {source_path}")
    
    # In a real pipeline, this would read from a database, API, etc.
    return {
        "source_path": source_path,
        "row_count": 1000,
        "status": "extracted"
    }


@task(name="transform_data")
def transform_data(extract_result: dict) -> dict:
    """Transform the extracted data (simulated)."""
    logger = get_run_logger()
    logger.info("Transforming data...")
    
    # In a real pipeline, this would perform actual transformations
    return {
        "source_path": extract_result["source_path"],
        "row_count": extract_result["row_count"],
        "transformed_path": "data/orders.csv",
        "status": "transformed"
    }


@task(name="validate_data")
def validate_data(config_path: str, transform_result: dict) -> dict:
    """Run Quivra validation on transformed data.
    
    This task acts as a quality gate. If validation fails, it will
    raise an exception, preventing downstream tasks from running.
    
    Args:
        config_path: Path to Quivra validation config
        transform_result: Result from transform task
        
    Returns:
        Validation summary dictionary
        
    Raises:
        ValueError: If validation fails
    """
    logger = get_run_logger()
    logger.info(f"Running Quivra validation with config: {config_path}")
    
    # Run validation
    result = validate(config_path)
    
    # Log results
    logger.info(f"Validation status: {'PASSED' if result.passed else 'FAILED'}")
    logger.info(f"Total metrics evaluated: {len(result.results)}")
    
    if result.violations:
        logger.warning(f"Found {len(result.violations)} violations:")
        for v in result.violations:
            logger.warning(
                f"  - {v['metric']} ({v['column'] or 'table'}): "
                f"{v['value']} violated {v['threshold_type']} {v['threshold']}"
            )
    
    # Fail task if validation failed
    if not result.passed:
        raise ValueError(
            f"Data quality validation failed with {len(result.violations)} violations. "
            "Pipeline execution stopped."
        )
    
    # Return summary for downstream tasks
    return {
        "passed": result.passed,
        "metric_count": len(result.results),
        "violation_count": len(result.violations),
        "exit_code": result.exit_code,
        "source_path": transform_result["transformed_path"]
    }


@task(name="load_data")
def load_data(validation_result: dict) -> dict:
    """Load validated data to destination (simulated).
    
    This task only runs if validation passed.
    """
    logger = get_run_logger()
    logger.info(f"Loading data from {validation_result['source_path']}")
    logger.info(f"Validation passed with {validation_result['metric_count']} metrics evaluated")
    
    # In a real pipeline, this would write to a database, data warehouse, etc.
    return {
        "status": "loaded",
        "row_count": 1000,
        "destination": "database.orders_table"
    }


@flow(name="Simple ETL with Validation")
def etl_with_validation(
    source_path: str = "data/orders_raw.csv",
    config_path: str = "config/orders_validation.yaml"
):
    """Main ETL flow with data quality validation gate.
    
    Args:
        source_path: Path to source data
        config_path: Path to Quivra validation config
    """
    logger = get_run_logger()
    logger.info("Starting ETL pipeline with validation")
    
    # Execute pipeline stages
    extract_result = extract_data(source_path)
    transform_result = transform_data(extract_result)
    validation_result = validate_data(config_path, transform_result)
    load_result = load_data(validation_result)
    
    logger.info(f"Pipeline completed successfully: {load_result['status']}")
    return load_result


if __name__ == "__main__":
    # Run the flow
    etl_with_validation()
