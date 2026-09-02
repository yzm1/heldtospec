import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from heldtospec.config import ThresholdRule
from heldtospec.log import logger


@dataclass(frozen=True)
class ThresholdViolation:
    metric: str
    column: str | None
    #: Usually a number. A pluggable validator may fail on a non-numeric metric
    #: result - a schema-drift payload, a JSON blob - and that verdict has to be
    #: representable, or it gets dropped. Every consumer formats this with
    #: `str()`/f-strings rather than doing arithmetic on it.
    value: float | str | None
    threshold_type: str  # "min" | "max" | "eq", or a validator's own name
    #: Mirrors `value`: the fallback branch of `_violation_from_outcome` sets
    #: this to the value itself when the validator declares no numeric bound.
    threshold: float | str | None
    #: Why the check failed, when a bound alone does not say it. Only pluggable
    #: validators set this; every renderer that predates it keeps working
    #: because it defaults to None and is read with `getattr`.
    message: str | None = None


def describe_violation(violation: Any) -> str:
    """One sentence saying what failed, for any renderer that needs a string.

    Accepts either a `ThresholdViolation` or the normalized dict from
    `api._violation_to_dict`, because outputs see the dict and the CLI sees the
    object.

    Two things every renderer got wrong on its own:

    * The `message` a pluggable validator writes was ignored, so junit reported
      a schema-drift failure as ``Value drift violated drift_detected threshold
      drift`` - the value, the validator's name and the value again.
    * `threshold_type` was assumed to be "max", "min" or "eq". `cli/errors.py`
      renders ``"↑ exceeds" if threshold_type == "max" else "↓ below"``, so a
      validator-named type printed as "below" regardless of what happened.

    A numeric violation is described exactly as before.
    """

    def field(name: str) -> Any:
        if isinstance(violation, Mapping):
            return violation.get(name)
        return getattr(violation, name, None)

    message = field("message")
    metric, column = field("metric"), field("column")
    where = f"{metric} on column '{column}'" if column else str(metric)

    kind, bound, value = field("threshold_type"), field("threshold"), field("value")
    if kind in ("max", "min", "eq"):
        operator = {"max": "exceeds max", "min": "below min", "eq": "!= required"}[kind]
        detail = f"{value} {operator} {bound}"
    else:
        # A validator's own name. The bound is the value again in that case, so
        # repeating it says nothing; the message carries the reason.
        detail = f"{kind} failed on value {value}"

    return f"{where}: {detail}" + (f" - {message}" if message else "")


def _not_nan(value: float) -> float | None:
    """`None` for NaN, the value otherwise.

    NaN is the one float that cannot be gated. Every comparison against it is
    False, so `nan < rule.min` and `nan > rule.max` both say "no violation" and
    a rule the user wrote reports success. `scipy` returns NaN where polars
    returns None - `ks_test` on an all-null column yields
    `MetricResult(value=nan, error=None)`, a silent success - so the caller's
    existing `None` guard, which warns that the gate did not run, never saw it.
    Mapping NaN onto that guard is the whole fix.

    Infinity is deliberately left alone: `inf > 0.1` is True, so an infinite
    value gates correctly and is a real result rather than an absent one.
    """
    return None if math.isnan(value) else value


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
                return _not_nan(float(parsed))
        except Exception:
            pass
        try:
            return _not_nan(float(value))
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
        return _not_nan(float(value))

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


def _violation_from_outcome(
    metric_name: str,
    column_name: str | None,
    value: float | str | None,
    validator: Any,
    outcome: Any,
) -> ThresholdViolation:
    """Describe a validator failure in the shape every renderer already reads.

    `cli/errors.py` renders a violation as `"↑ exceeds" if threshold_type ==
    "max" else "↓ below"`, so inventing a new `threshold_type` would print an
    exceeded maximum as "below". The three existing values are enough for every
    built-in validator; anything else keeps the validator's own name and relies
    on `message` to carry the reason.
    """
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    for attr, kind in (("max_value", "max"), ("min_value", "min"), ("eq_value", "eq")):
        bound = getattr(validator, attr, None)
        if bound is None:
            continue
        # A non-numeric value cannot be on one side of a bound. Fall through to
        # the validator-named branch, which carries the reason in `message`.
        if not numeric:
            break
        # A range validator carries both bounds; report the one that was passed.
        if kind == "max" and value <= bound:
            continue
        if kind == "min" and value >= bound:
            continue
        return ThresholdViolation(
            metric=metric_name,
            column=column_name,
            value=value,
            threshold_type=kind,
            threshold=float(bound),
            message=outcome.message,
        )
    return ThresholdViolation(
        metric=metric_name,
        column=column_name,
        value=value,
        threshold_type=getattr(validator, "name", "validator"),
        threshold=value,
        message=outcome.message,
    )


def apply_validators(
    results: list[dict[str, Any]],
    validators: dict[str, Any] | None,
    column_validators: dict[str, dict[str, Any]] | None,
    threshold_violations: list[ThresholdViolation],
) -> list[ThresholdViolation]:
    """Run the `validators:` block of a task and merge it with its thresholds.

    `AnalysisTask.validators` and `.column_validators` were declared in the
    config schema, documented with a YAML example, given a registry, five
    built-in implementations, a `create_validator()` factory and a
    `validate_results()` driver - and then read by nothing. A grep for
    `column_validators` over `src/` returned only the model definition. So a
    config whose quality gate was expressed as a validator was parsed, accepted,
    and never evaluated:

        columns:  {amount: [column_null_percentage]}     # value 25.0
        validators:
          column_null_percentage: {type: max, params: {max_value: 0}}

        $ heldtospec -c v1.yaml   ->  exit 0

    The field's own description promises "Validators override thresholds if both
    are specified for the same metric", which also could not happen; with a
    passing `max: 50` threshold beside a failing `max_value: 0` validator the
    run still exited 0.

    Returns the threshold violations that survive the override, plus one
    violation per failing validator.
    """
    if not validators and not column_validators:
        return threshold_violations

    from .validators import ValidationStatus, validate_results

    built: dict[str, Any] = {}
    built_columns: dict[str, dict[str, Any]] = {}
    for metric_name, config in (validators or {}).items():
        try:
            built[metric_name] = config.create_validator()
        except Exception as exc:
            logger.error(
                "Validator for metric '%s' could not be created and did not run: %s",
                metric_name,
                exc,
            )
    for column_name, by_metric in (column_validators or {}).items():
        for metric_name, config in by_metric.items():
            try:
                built_columns.setdefault(column_name, {})[metric_name] = (
                    config.create_validator()
                )
            except Exception as exc:
                logger.error(
                    "Validator for column '%s' metric '%s' could not be created "
                    "and did not run: %s",
                    column_name,
                    metric_name,
                    exc,
                )

    if not built and not built_columns:
        return threshold_violations

    # Whatever a validator covers, its verdict replaces the threshold's.
    covered = {(metric_name, None) for metric_name in built} | {
        (metric_name, column_name)
        for column_name, by_metric in built_columns.items()
        for metric_name in by_metric
    }

    def overridden(violation: ThresholdViolation) -> bool:
        return (violation.metric, violation.column) in covered or (
            violation.metric,
            None,
        ) in covered

    merged = [v for v in threshold_violations if not overridden(v)]

    for row, outcome in validate_results(results, built, built_columns):
        raw_metric_name = row.get("metric")
        metric_name = raw_metric_name if isinstance(raw_metric_name, str) else "unknown"
        raw_column_name = row.get("column")
        validated_column = raw_column_name if isinstance(raw_column_name, str) else None

        # A skip is `is_success`, so it would otherwise pass in silence - and
        # the built-in validators skip whenever the value is not a number
        # ("Cannot validate non-numeric value: n/a"). `check_thresholds` argues
        # this case out at length for the threshold path and warns; the two
        # paths should not disagree about it.
        if outcome.status is ValidationStatus.SKIPPED:
            logger.warning(
                "Validator on metric '%s'%s was not evaluated: %s",
                metric_name,
                f" for column '{validated_column}'" if validated_column else "",
                outcome.message or "the validator skipped it",
            )
            continue
        if outcome.is_success:
            continue

        # The validator has already decided this FAILED - a skip was handled
        # above and a pass returned early. Dropping it here because the value
        # will not coerce to a float discarded a verdict that was actually
        # reached: a custom validator failing on a string metric result (a
        # schema-drift payload, a JSON blob) produced no violation and the run
        # exited 0, with only a WARNING in a log nobody reads on a green build.
        #
        # The reason a number was demanded is that `ThresholdViolation.value`
        # was typed `float`; it now admits the raw value, and every consumer
        # formats it rather than computing with it.
        numeric_value = _coerce_numeric_value(row.get("value"))
        reported_value = (
            numeric_value if numeric_value is not None else row.get("value")
        )
        validator = built_columns.get(validated_column or "", {}).get(
            metric_name
        ) or built.get(metric_name)
        merged.append(
            _violation_from_outcome(
                str(metric_name), validated_column, reported_value, validator, outcome
            )
        )

    return merged
