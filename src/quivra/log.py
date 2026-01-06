# --- src/quivra/log.py ---
import logging
import sys
from pathlib import Path

# --- Configuration ---
DEFAULT_LOG_LEVEL = "INFO"
ENV_FILE_NAME = ".env"
LOGGER_NAME = "quivra"


# --- Helper Function ---
def get_log_level_from_env(env_path: Path) -> str:
    """Reads log level from .env file, returning default if not found/invalid."""
    level_str = DEFAULT_LOG_LEVEL
    if env_path.exists() and env_path.is_file():
        try:
            content = env_path.read_text(encoding="utf-8").strip()
            if "=" in content:
                key, value = content.split("=", 1)
                if key.strip().upper() == "LOG_LEVEL":
                    level_str = value.strip().upper()
            elif content:
                level_str = content.upper()
        except Exception as e:
            print(
                f"[PRE-LOG WARNING] Failed to parse .env file at {env_path}: {e}",
                file=sys.stderr,
            )
            level_str = DEFAULT_LOG_LEVEL
    return level_str


# --- Initialization ---
_log_level_str = get_log_level_from_env(Path(ENV_FILE_NAME))
_numeric_level = getattr(logging, _log_level_str, None)

if not isinstance(_numeric_level, int):
    print(
        f"[PRE-LOG WARNING] Invalid log level '{_log_level_str}' found, defaulting to {DEFAULT_LOG_LEVEL}.",
        file=sys.stderr,
    )
    _numeric_level = getattr(logging, DEFAULT_LOG_LEVEL)
    _log_level_str = DEFAULT_LOG_LEVEL

# Get the specific logger for the application *before* basicConfig
# This allows tests to potentially capture logs even if basicConfig runs multiple times
logger = logging.getLogger(LOGGER_NAME)

# Configure root logger only if our specific logger has no handlers yet
# This tries to prevent interference from multiple basicConfig calls in tests
if not logger.hasHandlers():
    logging.basicConfig(
        level=_numeric_level,
        format="%(levelname)-8s [%(name)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
        # force=True # Avoid force=True as it can interfere with pytest caplog
    )
    # Ensure our specific logger gets the level set by basicConfig
    logger.setLevel(_numeric_level)
    # Ensure it has a handler if basicConfig didn't add one (defensive)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter("%(levelname)-8s [%(name)s] %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False  # Prevent double logging if root also got configured
else:
    # If handlers already exist (e.g., from pytest), just set the level
    logger.setLevel(_numeric_level)
    for handler in logger.handlers:  # type: ignore[assignment]
        handler.setLevel(_numeric_level)


# Initial log message
logger.debug(
    f"Quivra logger '{LOGGER_NAME}' initialized. Effective log level: {_log_level_str} (numeric: {_numeric_level})"
)


# Function to allow changing level dynamically (e.g., from CLI args)
def set_log_level(level_name: str) -> None:
    """Sets the logging level for the Quivra logger."""
    new_level_val = getattr(logging, level_name.upper(), None)
    if isinstance(new_level_val, int):
        logger.setLevel(new_level_val)
        # Also update handlers associated *only* with this logger
        for handler in logger.handlers:
            handler.setLevel(new_level_val)
        # Use logger.info which respects the new level
        logger.info(f"Log level for '{LOGGER_NAME}' set to {level_name.upper()}")
    else:
        logger.warning(f"Attempted to set invalid log level: {level_name}")
