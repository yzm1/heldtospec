"""
Memory monitoring and management for Lydite.

This package provides utilities for tracking and limiting memory usage during
data quality validation operations. Requires psutil to be installed.

Usage:
    from lydite.memory import get_memory_usage, format_bytes, MemoryConfig

    current_mb = get_memory_usage()
    print(f"Using {format_bytes(current_mb * 1024 * 1024)}")

    config = MemoryConfig(max_memory_mb=8192, streaming_fallback=True)
"""

__all__ = [
    "get_memory_usage",
    "format_bytes",
    "check_memory_available",
    "get_system_memory_info",
    "MemoryConfig",
    "MemoryStats",
]

from lydite.memory.models import MemoryConfig, MemoryStats
from lydite.memory.utils import (
    check_memory_available,
    format_bytes,
    get_memory_usage,
    get_system_memory_info,
)
