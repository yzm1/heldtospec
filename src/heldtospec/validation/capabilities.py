# src/heldtospec/validation/capabilities.py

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
            # Capabilities live on the registry metadata, which is where
            # `@register(capabilities=...)` puts them. This used to read a
            # `requires_capabilities` attribute off the unwrapped callable -
            # an attribute `register()` never sets - so `required_caps` was
            # always None and every metric hit the `continue` below. The check
            # here has therefore never rejected anything; the copy in
            # validator.py - the one `planning.py` calls, twice, on every run -
            # reads the metadata and works.
            # An unknown metric must still raise from here.
            #
            # validator.py deliberately swallows this case (Finding 47),
            # because `validate_analysis_task` runs a dedicated existence
            # check right beside it that reports the name with a "did you
            # mean ...?" suggestion. This path has no such companion: the old
            # code called `registry.metric(metric_name)`, which raises for an
            # unknown metric, and re-raised it - so this function was, by
            # accident, the only thing failing a config that named a metric
            # that does not exist. Swallowing it here silently weakened
            # validation, which tests/integration/test_junit_ci_integration.py
            # caught.
            metadata = registry.get_metric_metadata(metric_name)
            required_caps = metadata.capabilities if metadata else None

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
                # Sorted, not set-ordered. Set iteration follows string hashes, which
                # Python randomises per process, so the same failure printed its
                # capabilities in a different order from one run to the next - against
                # the project's own rule that the same inputs produce the same result.
                required_str = sorted(str(c) for c in required_caps)
                provided_str = sorted(str(c) for c in strategy_capabilities)
                missing_str = sorted(str(c) for c in missing_caps)

                raise ConfigError(
                    f"Task '{task_config.name}': Metric '{metric_name}' needs {required_str} "
                    f"not fully provided by scope '{task_config.scope}' (provides {provided_str}). "
                    f"Missing: {missing_str}."
                )
        except ConfigError:
            raise
        except Exception as e:
            raise ConfigError(
                f"Error validating capabilities for metric '{metric_name}' in task '{task_config.name}': {e}"
            ) from e
