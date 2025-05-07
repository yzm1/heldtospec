# --- src/quivra/log.py ---
import logging
import sys
from pathlib import Path

_log_level_str = "INFO"  # Default
env_path = Path(".env")  # Assumes .env is in project root where script is run
if env_path.exists():
    try:
        content = env_path.read_text().strip()
        # Handles "LOG_LEVEL=DEBUG" or just "DEBUG"
        if "=" in content:
            key, value = content.split("=", 1)
            if key.strip().upper() == "LOG_LEVEL":
                _log_level_str = value.strip().upper()
        elif content:
            _log_level_str = content.upper()
    except Exception:
        # If .env is unreadable/misformatted, this will be caught, and default _log_level_str remains.
        # Cannot log here as logger is not yet configured.
        print(
            f"[PRE-LOG WARNING] Failed to parse .env file at {env_path}",
            file=sys.stderr,
        )
        pass  # Default to INFO

numeric_level = getattr(logging, _log_level_str, None)
if not isinstance(numeric_level, int):  # Fallback if level string is invalid
    print(
        f"[PRE-LOG WARNING] Invalid log level '{_log_level_str}' from .env, defaulting to INFO.",
        file=sys.stderr,
    )
    numeric_level = logging.INFO
    _log_level_str = "INFO"

logging.basicConfig(
    level=numeric_level,
    format="%(asctime)s %(levelname)-8s [%(name)s:%(lineno)d] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],  # Log to stdout
)

# Main logger for the application
logger = logging.getLogger("quivra")
# Initial log message now that logger is configured
logger.info(
    f"Quivra logger initialized. Effective log level: {_log_level_str} (numeric: {numeric_level})"
)
