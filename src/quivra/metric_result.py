# src/quivra/metric_result.py
"""Standardized container for metric output with backward compatibility."""

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MetricResult:
    """Standardized container for metric output.

    Provides a consistent return type for metrics with support for:
    - Primary scalar value (for thresholds, comparisons)
    - Additional structured details (serialized to JSON in output)
    - Error messages for graceful failures
    - Execution metadata (timing, warnings, etc.)

    Backward compatible with legacy metrics that return raw values.

    Attributes:
        value: Primary scalar value used for thresholds and comparisons
        details: Additional structured data (will be JSON-serialized in output)
        error: Error message if metric failed gracefully
        metadata: Metric execution metadata (timing, warnings, etc.)

    Examples:
        >>> # Simple scalar result
        >>> result = MetricResult(value=42.5)

        >>> # Result with details
        >>> result = MetricResult(
        ...     value=95.5,
        ...     details={"mean": 95.5, "std": 2.3, "count": 100}
        ... )

        >>> # Error result
        >>> result = MetricResult(
        ...     value=None,
        ...     error="Division by zero: empty dataset"
        ... )
    """

    # Primary scalar value (for thresholds, comparisons)
    value: int | float | bool | str | None

    # Additional structured data (serialized to JSON in output)
    details: dict[str, Any] = field(default_factory=dict)

    # Error message if metric failed gracefully
    error: str | None = None

    # Metric execution metadata
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_output_row(self) -> dict[str, Any]:
        """Convert to dict for DataFrame row.

        Returns:
            Dictionary with 'value' and optionally 'details'/'error' keys
            suitable for creating a DataFrame row.

        Examples:
            >>> result = MetricResult(value=42.5)
            >>> result.to_output_row()
            {'value': 42.5}

            >>> result = MetricResult(
            ...     value=100,
            ...     details={"mean": 100, "count": 10},
            ...     error=None
            ... )
            >>> row = result.to_output_row()
            >>> 'value' in row and 'details' in row
            True
        """
        row: dict[str, Any] = {"value": self.value}

        if self.details:
            row["details"] = json.dumps(self.details)

        if self.error:
            row["error"] = self.error

        return row

    @classmethod
    def from_legacy(cls, raw_value: Any) -> "MetricResult":
        """Wrap a legacy metric return value for backward compatibility.

        Handles various return types from legacy metrics:
        - MetricResult: returned as-is
        - dict: first numeric value becomes primary, rest as details
        - scalar (int/float/bool/None): becomes primary value
        - other: stored as detail with raw representation

        Args:
            raw_value: Raw value returned by a legacy metric

        Returns:
            MetricResult instance wrapping the raw value

        Examples:
            >>> # Already a MetricResult
            >>> result = MetricResult(value=42)
            >>> MetricResult.from_legacy(result) is result
            True

            >>> # Scalar value
            >>> result = MetricResult.from_legacy(42.5)
            >>> result.value
            42.5

            >>> # Dict with numeric values
            >>> result = MetricResult.from_legacy({"mean": 95.5, "count": 100})
            >>> result.value
            95.5
            >>> result.details
            {'mean': 95.5, 'count': 100}

            >>> # Non-numeric value
            >>> result = MetricResult.from_legacy("some string")
            >>> result.value is None
            True
            >>> result.details
            {'raw': 'some string'}
        """
        # Already a MetricResult
        if isinstance(raw_value, MetricResult):
            return raw_value

        # Dict output → use first numeric value as primary, rest as details
        if isinstance(raw_value, dict):
            primary = None
            for v in raw_value.values():
                if isinstance(v, (int, float)):
                    primary = v
                    break
            return cls(value=primary, details=raw_value)

        # Scalar types → use as primary value
        if isinstance(raw_value, (int, float, bool, str, type(None))):
            return cls(value=raw_value)

        # Other → store as detail
        return cls(value=None, details={"raw": str(raw_value)})
