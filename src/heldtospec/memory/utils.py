"""
Memory monitoring utilities.

Provides functions for checking memory usage, formatting memory sizes,
and verifying available memory before operations.
"""

import logging

logger = logging.getLogger(__name__)


def get_memory_usage() -> float:
    """
    Get current process memory usage in MB.

    psutil is an optional dependency (`heldtospec[memory]`). Without it this
    returns 0.0 and warns rather than raising: memory reporting is diagnostic,
    and a run must not fail because it could not measure itself. Callers that
    need to tell "no measurement" from "no memory used" should check whether
    psutil is importable rather than reading 0.0 as a measurement.

    Returns:
        float: Memory usage in megabytes (MB), or 0.0 if psutil is absent.
    """
    try:
        import psutil

        process = psutil.Process()
        mem_info = process.memory_info()
        return float(mem_info.rss) / (1024 * 1024)  # Convert bytes to MB
    except ImportError:
        logger.warning(
            "psutil not installed - cannot measure memory usage. "
            "Install with: pip install 'heldtospec[memory]'"
        )
        return 0.0


def format_bytes(size_bytes: float) -> str:
    """
    Format byte count as human-readable string.

    Args:
        size_bytes: Size in bytes

    Returns:
        str: Formatted string (e.g., "1.5 GB", "256 MB")

    Examples:
        >>> format_bytes(1024)
        '1.0 KB'
        >>> format_bytes(1536 * 1024 * 1024)
        '1.5 GB'
    """
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def check_memory_available(required_mb: float, buffer_mb: float = 500) -> bool:
    """
    Check if sufficient memory is available for an operation.

    Args:
        required_mb: Required memory in MB
        buffer_mb: Safety buffer in MB (default: 500)

    Returns:
        bool: True if sufficient memory is available. Also True when psutil is
        absent -- the check cannot be made, and refusing to proceed on a
        measurement that was never taken would block a run over a missing
        optional dependency.
    """
    try:
        import psutil

        vm = psutil.virtual_memory()
        available_mb = vm.available / (1024 * 1024)
        needed_mb = required_mb + buffer_mb

        if available_mb < needed_mb:
            logger.warning(
                f"Low memory: {format_bytes(available_mb * 1024 * 1024)} available, "
                f"{format_bytes(needed_mb * 1024 * 1024)} needed"
            )
            return False
        return True
    except ImportError:
        logger.warning(
            "psutil not installed - cannot check available memory. "
            "Install with: pip install 'heldtospec[memory]'"
        )
        return True  # Assume OK if we can't check


def get_system_memory_info() -> dict | None:
    """
    Get comprehensive system memory information.

    Returns:
        dict: Memory info with keys: total, available, used, percent
              Returns None if psutil is not installed
    """
    try:
        import psutil

        vm = psutil.virtual_memory()
        return {
            "total_mb": vm.total / (1024 * 1024),
            "available_mb": vm.available / (1024 * 1024),
            "used_mb": vm.used / (1024 * 1024),
            "percent": vm.percent,
        }
    except ImportError:
        logger.debug("psutil not installed - memory info unavailable")
        return None
