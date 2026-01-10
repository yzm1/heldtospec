# src/quivra/validation/capabilities.py

from .. import registry
from ..capabilities import ScopeCapability
from ..config import AnalysisTask
from ..config.utils import get_all_metrics_from_task
from ..errors import ConfigError
from ..log import logger


def validate_metric_capabilities(
    task_config: AnalysisTask, strategy_capabilities: set[ScopeCapability]
) -> None:
    """
    Validates that the task's scope (strategy) provides all capabilities
    required by the configured metrics.
    """
    for metric_name, _ in get_all_metrics_from_task(task_config):
        try:
            metric_obj = registry.metric(metric_name)
            original_metric_callable = getattr(metric_obj, "__wrapped__", metric_obj)
            required_caps = getattr(
                original_metric_callable, "requires_capabilities", None
            )

            if required_caps is None:
                # Debug level
                logger.debug(
                    f"Metric '{metric_name}' in task '{task_config.name}' no 'requires_capabilities'. Skipping."
                )
                continue
            if not isinstance(required_caps, set):
                logger.error(
                    f"Metric '{metric_name}' 'requires_capabilities' not a set. Type: {type(required_caps)}."
                )
                continue
            if not required_caps.issubset(strategy_capabilities):
                missing_caps = required_caps - strategy_capabilities
                # Format logic from original code
                required_str = {str(c) for c in required_caps}
                provided_str = {str(c) for c in strategy_capabilities}
                missing_str = {str(c) for c in missing_caps}

                raise ConfigError(
                    f"Task '{task_config.name}': Metric '{metric_name}' needs {required_str} "
                    f"not fully by strategy '{task_config.scope}' (provides {provided_str}). "
                    f"Missing: {missing_str}."
                )
        except ConfigError:
            raise
        except Exception as e:
            raise ConfigError(
                f"Error validating capabilities for metric '{metric_name}' in task '{task_config.name}': {e}"
            ) from e
