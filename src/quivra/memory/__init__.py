"""
Memory monitoring and management for Quivra.

This package provides utilities for tracking and limiting memory usage during
data quality validation operations. Requires psutil to be installed.

Usage:
    from quivra.memory import get_memory_usage, format_bytes

    current_mb = get_memory_usage()
    print(f"Using {format_bytes(current_mb * 1024 * 1024)}")
"""

__all__ = [
    "get_memory_usage",
    "format_bytes",
    "check_memory_available",
]

from quivra.memory.utils import (
    check_memory_available,
    format_bytes,
    get_memory_usage,
)
