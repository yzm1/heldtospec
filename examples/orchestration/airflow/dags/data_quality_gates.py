"""
Multi-stage data quality pipeline with conditional branching.

This DAG demonstrates advanced patterns:
- Multiple validation checkpoints (source and output)
- Conditional branching based on validation results
- Alert handling for failures
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.python import (
    BranchPythonOperator,
    PythonOperator,
)

logger = logging.getLogger(__name__)


def extract_source_data():
    """Simulate extracting data from source system."""
    logger.info("Extracting customer data from source...")
    return {"status": "success", "source": "crm_database"}


def validate_source_data():
    """Validate raw data before processing."""
    from heldtospec import validate

    config_path = Path(__file__).parent.parent / "config" / "customers_validation.yaml"
    logger.info(f"Validating source data with config: {config_path}")

    try:
        results = validate(str(config_path))

        logger.info(f"Source validation: {results.passed}")

        if not results.passed:
            error_msg = (
                f"Source validation failed with {len(results.violations)} "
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
        logger.error(f"Source validation error: {str(e)}")
        raise


def transform_data():
    """Simulate data transformation."""
    logger.info("Transforming customer data...")
    # In real scenario: apply business logic, enrichments, etc.
    return {"status": "success"}


def validate_transformed_data(**context):
    """Validate transformed data and decide next step."""
    from heldtospec import validate

    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    logger.info(f"Validating transformed data with config: {config_path}")

    try:
        results = validate(str(config_path))

        logger.info(f"Output validation: {results.passed}")
        logger.info(f"Metric results: {len(results.results)}")

        # Store validation results
        context["task_instance"].xcom_push(
            key="output_validation",
            value={
                "passed": results.passed,
                "metric_count": len(results.results),
                "violation_count": len(results.violations),
                "exit_code": results.exit_code,
            },
        )

        # Branch based on validation results
        if results.passed:
            logger.info("Validation passed - proceeding to load")
            return "load_to_warehouse"
        else:
            logger.warning("Validation failed - sending alert")
            return "send_failure_alert"

    except Exception as e:
        logger.error(f"Output validation error: {str(e)}")
        # On error, send alert
        return "send_failure_alert"


def load_to_warehouse(**context):
    """Load validated data to warehouse."""
    validation_results = context["task_instance"].xcom_pull(
        task_ids="validate_output", key="output_validation"
    )
    logger.info(f"Loading data to warehouse: {validation_results}")
    # In real scenario: write to Snowflake, BigQuery, etc.
    return {"status": "success", "rows_loaded": 1000}


def send_failure_alert(**context):
    """Send alert when validation fails."""
    validation_results = context["task_instance"].xcom_pull(
        task_ids="validate_output", key="output_validation"
    )

    if validation_results:
        logger.error(
            "ALERT: Validation failed with %s violation(s); exit code %s",
            validation_results.get("violation_count", 0),
            validation_results.get("exit_code"),
        )
    else:
        logger.error("ALERT: Validation error occurred")

    # In real scenario: send to Slack, PagerDuty, email, etc.
    return {"status": "alert_sent"}


default_args = {
    "owner": "data_team",
    "depends_on_past": False,
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    "multi_stage_quality_gates",
    default_args=default_args,
    description="Multi-stage validation with conditional routing",
    schedule="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    tags=["data-quality", "heldtospec", "example", "advanced"],
) as dag:
    # Extraction phase
    extract_source = PythonOperator(
        task_id="extract_source",
        python_callable=extract_source_data,
    )

    # Validate source data (fail fast if source is bad)
    validate_source = PythonOperator(
        task_id="validate_source",
        python_callable=validate_source_data,
    )

    # Transformation phase
    transform = PythonOperator(
        task_id="transform",
        python_callable=transform_data,
    )

    # Validate output and decide next step (branch)
    validate_output = BranchPythonOperator(
        task_id="validate_output",
        python_callable=validate_transformed_data,
    )

    # Load path (success)
    load = PythonOperator(
        task_id="load_to_warehouse",
        python_callable=load_to_warehouse,
    )

    # Alert path (failure)
    alert = PythonOperator(
        task_id="send_failure_alert",
        python_callable=send_failure_alert,
    )

    # End task (both branches converge here)
    end = EmptyOperator(
        task_id="end",
        trigger_rule="none_failed_min_one_success",
    )

    # Define task dependencies
    extract_source >> validate_source >> transform >> validate_output
    validate_output >> [load, alert]
    [load, alert] >> end
