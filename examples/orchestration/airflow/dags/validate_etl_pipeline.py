"""
Simple ETL pipeline with HeldToSpec validation gate.

This DAG demonstrates basic integration: run HeldToSpec validation
and fail the task if validation fails.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.providers.standard.operators.python import PythonOperator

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
    """Run HeldToSpec validation on orders data."""
    from heldtospec import validate

    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    logger.info(f"Running validation with config: {config_path}")

    try:
        results = validate(str(config_path))

        # Log validation summary
        logger.info(f"Validation complete: {results.passed}")
        logger.info(f"Metric results: {len(results.results)}")
        logger.info(f"Threshold violations: {len(results.violations)}")

        # Push results to XCom for downstream tasks
        context["task_instance"].xcom_push(
            key="validation_results",
            value={
                "passed": results.passed,
                "metric_count": len(results.results),
                "violation_count": len(results.violations),
                "exit_code": results.exit_code,
            },
        )

        # Fail task if validation failed
        if not results.passed:
            error_msg = (
                f"Validation failed with {len(results.violations)} "
                f"threshold violation(s); exit code {results.exit_code}"
            )
            logger.error(error_msg)
            for violation in results.violations:
                logger.error(
                    "  - %s[%s]: %s",
                    violation["metric"],
                    violation["column"],
                    violation["value"],
                )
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
    description="ETL pipeline with HeldToSpec validation gate",
    schedule="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    tags=["data-quality", "heldtospec", "example"],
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
    )

    load = PythonOperator(
        task_id="load",
        python_callable=load_data,
    )

    extract >> transform >> validate >> load
