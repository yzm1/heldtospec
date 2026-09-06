"""Metric result normalization shared by evaluator execution paths."""

import json
import logging
import re
from typing import Any

from .config import ColumnMetricRule, MetricSpec
from .config.utils import parse_metric_spec
from .metric_result import MetricResult, json_safe
from .registry import _reject_silent_nan

logger = logging.getLogger(__name__)

#: Evaluator records that represent setup or whole-slice failures.
ERROR_METRIC_NAMES = frozenset({"EVALUATOR_SETUP_ERROR", "SLICE_EVALUATION_ERROR"})


def is_error_record(record: dict[str, Any]) -> bool:
    """Return whether a result row represents any execution failure."""
    return bool(
        record.get("error")
        or str(record.get("value", "")).startswith("ERROR:")
        or record.get("metric") in ERROR_METRIC_NAMES
    )


def _metrics_for_col(
    col_name: str, rules: list[ColumnMetricRule], default_metrics: list[MetricSpec]
) -> list[tuple[str, dict[str, Any]]]:
    """Return the first matching column rule, or the default metric list."""
    for rule in rules:
        for pattern in rule.cols:
            try:
                # Literal equality first, then the regex -- the same rule
                # `planning_bindings` uses, and it has to be the same rule.
                #
                # This decided literal-vs-regex by looking for a
                # metacharacter in the pattern, so a column whose *name*
                # contains one was matched only as a regex, against itself:
                #
                #     pattern 'price(usd)', column 'price(usd)'
                #       planning    -> bound
                #       evaluation  -> no match, falls back to default_metrics
                #
                # Preflight accepted the rule, the planner bound the metric to
                # the column, and the run then computed something else and
                # exited 0. Names like `price(usd)`, `a+b` and `rate%` are
                # ordinary in spreadsheet-exported CSV headers.
                matches = (
                    pattern == col_name or re.fullmatch(pattern, col_name) is not None
                )
            except re.error as error:
                logger.error(
                    "Invalid regex pattern '%s' found in column_metrics rule. "
                    "Skipping pattern. Error: %s",
                    pattern,
                    error,
                )
                continue
            if matches:
                logger.debug(
                    "Column '%s' matched rule with pattern '%s'. Applying %d "
                    "metric(s).",
                    col_name,
                    pattern,
                    len(rule.metrics),
                )
                return [parse_metric_spec(spec) for spec in rule.metrics]
    logger.debug(
        "Column '%s' did not match any specific rule. Applying %d default metric(s).",
        col_name,
        len(default_metrics),
    )
    return [parse_metric_spec(spec) for spec in default_metrics]


def _serialize_metric_value(metric_name: str, task_name: str, value: Any) -> Any:
    """Convert a metric value to a DataFrame-safe scalar."""
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, allow_nan=False)
        except ValueError:
            return json.dumps(json_safe(value))
        except TypeError as error:
            logger.error(
                "Metric '%s' for AnalysisTask '%s' produced a complex type "
                "that could not be JSON serialized: %s. Storing as string "
                "representation.",
                metric_name,
                task_name,
                error,
            )
            return str(value)
    if not isinstance(value, (str, int, float, bool, type(None))):
        logger.warning(
            "Metric '%s' for AnalysisTask '%s' produced an unusual "
            "non-scalar, non-JSON-serializable type: %s. Storing as string "
            "representation.",
            metric_name,
            task_name,
            type(value),
        )
        return str(value)
    return value


def _process_metric_result(
    metric_name: str, task_name: str, result: MetricResult
) -> dict[str, Any]:
    """Normalize every execution path to the evaluator record contract."""
    normalized = _reject_silent_nan(result, metric_name)
    output: dict[str, Any] = {}
    if normalized.error:
        output["value"] = f"ERROR: {normalized.error}"
        output["error"] = normalized.error
    else:
        output["value"] = _serialize_metric_value(
            metric_name, task_name, normalized.value
        )
    if normalized.details:
        output["details"] = json_safe(normalized.details)
    return output
