"""
Simple ETL pipeline with Quivra validation gate.

This DAG demonstrates basic integration: run Quivra validation
and fail the task if validation fails.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator

logger = logging.getLogger(__name__)


def extract_data():
    """Simulate data extraction."""
    logger.info("Extracting data from source...")
    # In real scenario: read from DB, API, etc.
    return {"status": "success", "rows": 1000}


def transform_data():
    """Simulate data transformation."""
    logger.info("Transforming data...")
    # In real scenario: apply business logic
    return {"status": "success"}


def validate_orders(**context):
    """Run Quivra validation on orders data."""
    from quivra import validate

    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    logger.info(f"Running validation with config: {config_path}")

    try:
        results = validate(str(config_path))

        # Log validation summary
        logger.info(f"Validation complete: {results.passed}")
        logger.info(f"Total tasks: {len(results.tasks)}")
        logger.info(f"Passed: {sum(1 for t in results.tasks if t.passed)}")
        logger.info(f"Failed: {sum(1 for t in results.tasks if not t.passed)}")

        # Push results to XCom for downstream tasks
        context["task_instance"].xcom_push(
            key="validation_results",
            value={
                "passed": results.passed,
                "total_tasks": len(results.tasks),
                "failed_tasks": [t.name for t in results.tasks if not t.passed],
            },
        )

        # Fail task if validation failed
        if not results.passed:
            failed_tasks = [t for t in results.tasks if not t.passed]
            error_msg = f"Validation failed: {len(failed_tasks)} tasks failed"
            logger.error(error_msg)
            for task in failed_tasks:
                logger.error(f"  - {task.name}: {task.error}")
            raise ValueError(error_msg)

        return "success"

    except Exception as e:
        logger.error(f"Validation error: {str(e)}")
        raise


def load_data(**context):
    """Simulate data loading."""
    # Get validation results from XCom
    validation_results = context["task_instance"].xcom_pull(
        task_ids="validate", key="validation_results"
    )
    logger.info(f"Loading validated data: {validation_results}")
    # In real scenario: write to warehouse
    return {"status": "success"}


default_args = {
    "owner": "data_team",
    "depends_on_past": False,
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    "validate_etl_pipeline",
    default_args=default_args,
    description="ETL pipeline with Quivra validation gate",
    schedule_interval="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    tags=["data-quality", "quivra", "example"],
) as dag:
    extract = PythonOperator(
        task_id="extract",
        python_callable=extract_data,
    )

    transform = PythonOperator(
        task_id="transform",
        python_callable=transform_data,
    )

    validate = PythonOperator(
        task_id="validate",
        python_callable=validate_orders,
        provide_context=True,
    )

    load = PythonOperator(
        task_id="load",
        python_callable=load_data,
        provide_context=True,
    )

    extract >> transform >> validate >> load
