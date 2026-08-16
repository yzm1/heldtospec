import contextlib
import json
from typing import Any

import questionary  # type: ignore

from ...config import ThresholdRule
from ...errors import ConfigError
from ...registry import get_metric_metadata
from ..utils.prompts import safe_print

_TRUE_WORDS = frozenset({"true", "yes", "y", "1", "t", "on"})
_FALSE_WORDS = frozenset({"false", "no", "n", "0", "f", "off"})


def _coerce(text: str, target: type) -> Any:
    """Turn a typed answer into the type the metric declared.

    Raises ValueError so the caller can re-prompt, which is why unrecognised
    boolean words are rejected rather than quietly treated as False - the
    previous `val_str.lower() in ("true", "yes", "1", "t")` silently turned a
    typo into `False`.
    """
    if target is bool:
        lowered = text.strip().lower()
        if lowered in _TRUE_WORDS:
            return True
        if lowered in _FALSE_WORDS:
            return False
        raise ValueError(f"expected true/false, got {text!r}")
    if target is int:
        return int(text)
    if target is float:
        return float(text)
    if target is list:
        return [item.strip() for item in text.split(",") if item.strip()]
    if target is dict:
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError(f"expected a JSON object, got {type(parsed).__name__}")
        return parsed
    return text


def prompt_metric_parameters(metric_name: str) -> dict[str, Any] | None:
    """Prompts for parameters if the metric requires them."""
    try:
        metadata = get_metric_metadata(metric_name)
    except ConfigError:
        # Metric isn't registered / has no metadata - nothing to prompt for.
        return None

    if not metadata.parameters:
        return None

    params = {}
    print_result = questionary.print(
        f"Configuring parameters for '{metric_name}':", style="fg:cyan"
    )
    safe_print(print_result)

    for param_name, param_info in metadata.parameters.items():
        # Registration stores `type` as a Python *type object* - see
        # `registry._validate_parameters`, which restricts it to
        # str/int/float/bool/list/dict. This used to compare it against the
        # strings "int"/"float"/"bool"; `<class 'bool'> == "bool"` is False,
        # so every branch fell through and every answer was stored as a
        # string. The wizard then wrote configs its own validator rejects:
        # `case_sensitive: 'true'` -> "expected type bool, got str".
        p_type = param_info.get("type", str)
        type_name = getattr(p_type, "__name__", str(p_type))
        default_val = param_info.get("default")
        # `False` matches registry._validate_parameters. Defaulting to True
        # here made a parameter registered without an explicit `required`
        # look mandatory, so its default could not be accepted by pressing
        # enter - and registration guarantees such a parameter *has* one.
        is_required = param_info.get("required", False)

        prompt_text = f"  {param_name} ({type_name})"
        if not is_required:
            prompt_text += f" [default: {default_val}]"

        while True:
            val_str = questionary.text(prompt_text + ":").ask()
            if val_str is None:  # Cancelled
                return None

            if not val_str and not is_required:
                # Use default
                if default_val is not None:
                    params[param_name] = default_val
                break

            if not val_str and is_required:
                print("  Value is required.")
                continue

            try:
                params[param_name] = _coerce(val_str, p_type)
                break
            except ValueError as exc:
                print(f"  Invalid value for type {type_name}: {exc}")

    return params


def prompt_thresholds(metrics: list[str | dict]) -> dict[str, ThresholdRule]:
    """Prompts for thresholds for the selected metrics."""
    thresholds = {}

    # Extract simple names from metrics list (which might contain dicts for parameterized ones)
    metric_names = []
    for m in metrics:
        if isinstance(m, str):
            metric_names.append(m)
        elif isinstance(m, dict):
            metric_names.extend(m.keys())

    if not metric_names:
        return {}

    confirm_prompt = questionary.confirm(
        "Do you want to define quality thresholds?", default=False
    )
    if not confirm_prompt.ask():
        return {}

    checkbox_prompt = questionary.checkbox(
        "Select metrics to add thresholds for:", choices=metric_names
    )
    selected_metrics = checkbox_prompt.ask()
    if not selected_metrics:
        return {}

    for m_name in selected_metrics:
        print_result = questionary.print(f"Thresholds for '{m_name}':", style="fg:cyan")
        safe_print(print_result)

        min_val = questionary.text("  Min value (leave empty to skip):").ask()
        max_val = questionary.text("  Max value (leave empty to skip):").ask()
        eq_val = questionary.text("  Exact match value (leave empty to skip):").ask()

        rule_args = {}
        if min_val:
            with contextlib.suppress(ValueError):
                rule_args["min"] = float(min_val)
        if max_val:
            with contextlib.suppress(ValueError):
                rule_args["max"] = float(max_val)
        if eq_val:
            with contextlib.suppress(ValueError):
                rule_args["eq"] = float(eq_val)

        if rule_args:
            thresholds[m_name] = ThresholdRule(**rule_args)

    return thresholds
