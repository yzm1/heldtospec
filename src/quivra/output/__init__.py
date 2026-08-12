from . import (
    email,  # Register email (SMTP) plugin
    junit,  # Register junit plugin
    plugins,  # Register built-in plugins
    prometheus,  # Register Prometheus plugin
    s3,  # Register S3 plugin
    slack,  # Register Slack webhook plugin
    teams,  # Register Microsoft Teams plugin
)
from .base import OutputTarget
from .processing import results_to_dataframe
from .registry import output_registry, register_output

__all__ = ["OutputTarget", "register_output", "output_registry", "results_to_dataframe"]
