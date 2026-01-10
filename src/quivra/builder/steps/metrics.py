import contextlib
from typing import Any

import questionary  # type: ignore

from ...config import ThresholdRule
from ...registry import get_metric_metadata


def prompt_metric_parameters(metric_name: str) -> dict[str, Any] | None:
    """Prompts for parameters if the metric requires them."""
    try:
        metadata = get_metric_metadata(metric_name)
    except Exception:
        return None

    if not metadata.parameters:
        return None

    params = {}
    print_result = questionary.print(
        f"Configuring parameters for '{metric_name}':", style="fg:cyan"
    )
    if print_result is not None:
        try:
            print_result.ask()
        except Exception:
            pass

    for param_name, param_info in metadata.parameters.items():
        p_type = param_info.get("type", "str")
        default_val = param_info.get("default")
        is_required = param_info.get("required", True)

        prompt_text = f"  {param_name} ({p_type})"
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

            # Type conversion
            try:
                if p_type == "int":
                    params[param_name] = int(val_str)
                elif p_type == "float":
                    params[param_name] = float(val_str)
                elif p_type == "bool":
                    params[param_name] = val_str.lower() in ("true", "yes", "1", "t")
                else:
                    params[param_name] = val_str
                break
            except ValueError:
                print(f"  Invalid value for type {p_type}.")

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
        if print_result:
            try:
                print_result.ask()
            except Exception:
                pass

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
