from dataclasses import dataclass
from typing import Any

from quivra.config import ThresholdRule
from quivra.log import logger


@dataclass(frozen=True)
class ThresholdViolation:
    metric: str
    column: str | None
    value: float
    threshold_type: str  # "min" | "max" | "eq"
    threshold: float


def _coerce_numeric_value(value: Any) -> float | None:
    import json

    if value is None:
        return None

    # Errors are propagated as strings like "ERROR: ..."
    if isinstance(value, str):
        if value.startswith("ERROR:"):
            return None
        # Sometimes values may be JSON-serialized numbers.
        try:
            parsed = json.loads(value)
            if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
                return float(parsed)
        except Exception:
            pass
        try:
            return float(value)
        except Exception:
            return None

    if isinstance(value, bool):
        # A boolean metric is the natural way to write "did this go wrong",
        # and `max: 0` is the natural gate for it. Returning None here meant
        # every such threshold was silently skipped - `volume_anomaly` could
        # detect the anomaly, return True, and the run still exited 0. Finding
        # 200 gave that a warning; it should not need one.
        return 1.0 if value else 0.0

    if isinstance(value, (int, float)):
        return float(value)

    return None


def _describe(rule: ThresholdRule) -> str:
    """The parts of a rule that are actually set, for the warning above."""
    parts = [
        f"{name}={getattr(rule, name)}"
        for name in ("eq", "min", "max")
        if getattr(rule, name) is not None
    ]
    return ", ".join(parts) or "no bound set"


def check_thresholds(
    results: list[dict[str, Any]],
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]],
) -> list[ThresholdViolation]:
    violations: list[ThresholdViolation] = []

    for row in results:
        metric_name = row.get("metric")
        if not isinstance(metric_name, str) or not metric_name:
            continue

        column_name = row.get("column")
        if not isinstance(column_name, str):
            column_name = None

        rule: ThresholdRule | None = None
        if column_name and column_name in column_thresholds:
            rule = column_thresholds[column_name].get(metric_name)
        if rule is None:
            rule = thresholds.get(metric_name)
        if rule is None:
            continue

        numeric_value = _coerce_numeric_value(row.get("value"))
        if numeric_value is None:
            # A rule was configured and cannot be applied. Skipping is right -
            # `scope: each_column` broadcasts a task-level threshold across
            # every column, so a numeric rule meeting a string column is
            # ordinary and must not fail the run - but skipping *silently* is
            # not: the user wrote a gate, and nothing said it did not run.
            #
            #   thresholds: {judge_expert_score_consistency: {max: 0.1}}
            #   -> details showed mean_abs_diff 0.5, exit 0, no threshold column
            logger.warning(
                "Threshold on metric '%s'%s was not evaluated: the metric "
                "produced %r, which is not a number. The rule (%s) did not run.",
                metric_name,
                f" for column '{column_name}'" if column_name else "",
                row.get("value"),
                _describe(rule),
            )
            continue

        if rule.eq is not None and numeric_value != rule.eq:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="eq",
                    threshold=rule.eq,
                )
            )

        if rule.min is not None and numeric_value < rule.min:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="min",
                    threshold=rule.min,
                )
            )

        if rule.max is not None and numeric_value > rule.max:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="max",
                    threshold=rule.max,
                )
            )

    return violations
