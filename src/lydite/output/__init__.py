from . import email as email  # Register email (SMTP) plugin
from . import junit as junit  # Register junit plugin
from . import plugins as plugins  # Register built-in plugins
from . import prometheus as prometheus  # Register Prometheus plugin
from . import s3 as s3  # Register S3 plugin
from . import slack as slack  # Register Slack webhook plugin
from . import teams as teams  # Register Microsoft Teams plugin
from .base import OutputTarget
from .processing import results_to_dataframe
from .registry import output_registry, register_output

__all__ = ["OutputTarget", "register_output", "output_registry", "results_to_dataframe"]
