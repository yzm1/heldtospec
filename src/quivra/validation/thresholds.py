from dataclasses import dataclass
from typing import Any

from quivra.config import ThresholdRule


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
        return None

    if isinstance(value, (int, float)):
        return float(value)

    return None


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
