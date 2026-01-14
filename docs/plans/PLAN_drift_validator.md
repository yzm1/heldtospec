# Planning Doc: Relative Change Validator Example (11.8.5)

**Task**: Create example relative change validator for drift detection
**Complexity**: Medium
**Priority**: Could
**Status**: Planning

## Overview

Create a comprehensive example showing how to implement a custom validator that detects relative changes in metrics compared to previous runs. This is useful for drift detection, regression testing, and monitoring data quality over time.

## Goals

1. Demonstrate custom validator implementation
2. Show how to compare current vs previous metric values
3. Detect significant relative changes (percentage thresholds)
4. Support multiple comparison modes (previous run, baseline, moving average)
5. Provide clear documentation and usage examples

## Non-Goals

- Persistent storage system (use simple JSON file for demo)
- Complex statistical models (keep simple for clarity)
- Real-time monitoring infrastructure
- Multi-environment comparison

## Design

### Validator Architecture

The validator will use Quivra's pluggable validator system:

```python
from quivra.validation.registry import register_validator
from quivra.validation.base import Validator

@register_validator("relative_change")
class RelativeChangeValidator(Validator):
    """Validate that metric didn't change more than threshold."""
    
    def __init__(self, max_change_pct: float, baseline_path: str):
        self.max_change_pct = max_change_pct
        self.baseline_path = baseline_path
    
    def validate(self, value: float, context: dict) -> tuple[bool, str | None]:
        # Load baseline, compare, return result
        pass
```

### Configuration Format

```yaml
analysis_tasks:
  - name: monitor_quality
    dataset: production_data
    scope: table
    checks:
      - row_count
      - column_null_percentage
    
    validators:
      row_count:
        type: relative_change
        params:
          max_change_pct: 10.0  # Alert if >10% change
          baseline_path: .quivra/baselines.json
          comparison_mode: previous  # previous, baseline, moving_avg
          
      column_null_percentage:
        type: relative_change
        params:
          max_change_pct: 5.0
          baseline_path: .quivra/baselines.json
```

### Comparison Modes

1. **previous**: Compare to last run
   - `abs(current - previous) / previous * 100 > threshold`

2. **baseline**: Compare to established baseline
   - `abs(current - baseline) / baseline * 100 > threshold`

3. **moving_avg**: Compare to moving average
   - `abs(current - avg(last_n)) / avg(last_n) * 100 > threshold`

### Implementation Plan

#### File: `examples/custom_validators/drift.py`

```python
"""
Example: Relative Change Validator for Drift Detection

This example demonstrates how to create a custom validator that detects
significant changes in metric values compared to previous runs. Useful for:
- Data quality monitoring
- Drift detection
- Regression testing
- Anomaly detection

Usage:
    analysis_tasks:
      - name: monitor_drift
        dataset: my_data
        scope: table
        checks:
          - row_count
        validators:
          row_count:
            type: relative_change
            params:
              max_change_pct: 10.0
              baseline_path: .quivra/baselines.json

Installation:
    No additional dependencies required (uses built-in JSON)

Workflow:
    1. First run: Establishes baseline
    2. Subsequent runs: Compares to baseline/previous
    3. Alerts on significant changes
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from quivra.log import logger
from quivra.validation.base import Validator
from quivra.validation.registry import register_validator


class BaselineStorage:
    """Simple JSON-based storage for baseline metrics."""
    
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
    
    def load(self) -> dict[str, Any]:
        """Load baseline data from file."""
        if not self.path.exists():
            return {"version": "1.0", "metrics": {}, "history": []}
        
        with open(self.path, "r") as f:
            return json.load(f)
    
    def save(self, data: dict[str, Any]) -> None:
        """Save baseline data to file."""
        with open(self.path, "w") as f:
            json.dump(data, f, indent=2)
    
    def get_metric_history(
        self, task_name: str, metric_name: str, column: str | None = None
    ) -> list[dict]:
        """Get history for a specific metric."""
        data = self.load()
        key = self._make_key(task_name, metric_name, column)
        return data.get("metrics", {}).get(key, {}).get("history", [])
    
    def record_metric(
        self,
        task_name: str,
        metric_name: str,
        value: float,
        column: str | None = None,
        timestamp: str | None = None,
    ) -> None:
        """Record a new metric value."""
        data = self.load()
        
        if "metrics" not in data:
            data["metrics"] = {}
        
        key = self._make_key(task_name, metric_name, column)
        
        if key not in data["metrics"]:
            data["metrics"][key] = {
                "task": task_name,
                "metric": metric_name,
                "column": column,
                "history": [],
            }
        
        entry = {
            "value": value,
            "timestamp": timestamp or datetime.now().isoformat(),
        }
        
        data["metrics"][key]["history"].append(entry)
        
        # Keep last 100 entries to avoid unbounded growth
        if len(data["metrics"][key]["history"]) > 100:
            data["metrics"][key]["history"] = data["metrics"][key]["history"][-100:]
        
        self.save(data)
    
    @staticmethod
    def _make_key(task_name: str, metric_name: str, column: str | None) -> str:
        """Create unique key for metric."""
        parts = [task_name, metric_name]
        if column:
            parts.append(column)
        return "::".join(parts)


@register_validator("relative_change")
class RelativeChangeValidator(Validator):
    """Validator that checks for significant relative changes from baseline.
    
    Parameters:
        max_change_pct: Maximum allowed percentage change (e.g., 10.0 for 10%)
        baseline_path: Path to JSON file storing baselines
        comparison_mode: How to compare values:
            - 'previous': Compare to last run
            - 'baseline': Compare to first recorded value
            - 'moving_avg': Compare to moving average of last N runs
        window_size: Number of previous runs to average (for moving_avg mode)
        record_value: Whether to record current value for future comparisons
    """
    
    def __init__(
        self,
        max_change_pct: float,
        baseline_path: str = ".quivra/baselines.json",
        comparison_mode: Literal["previous", "baseline", "moving_avg"] = "previous",
        window_size: int = 5,
        record_value: bool = True,
    ):
        self.max_change_pct = max_change_pct
        self.storage = BaselineStorage(Path(baseline_path))
        self.comparison_mode = comparison_mode
        self.window_size = window_size
        self.record_value = record_value
    
    def validate(self, value: float, context: dict[str, Any]) -> tuple[bool, str | None]:
        """Validate that value hasn't changed too much from baseline.
        
        Args:
            value: Current metric value
            context: Validation context (task_name, metric_name, column, etc.)
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        task_name = context.get("task_name", "unknown")
        metric_name = context.get("metric_name", "unknown")
        column = context.get("column")
        
        # Get history
        history = self.storage.get_metric_history(task_name, metric_name, column)
        
        # First run: establish baseline
        if not history:
            if self.record_value:
                self.storage.record_metric(task_name, metric_name, value, column)
            logger.info(
                f"Establishing baseline for {metric_name}: {value} "
                f"(max change: {self.max_change_pct}%)"
            )
            return True, None
        
        # Get comparison value based on mode
        if self.comparison_mode == "previous":
            comparison_value = history[-1]["value"]
            mode_label = "previous run"
        elif self.comparison_mode == "baseline":
            comparison_value = history[0]["value"]
            mode_label = "baseline"
        elif self.comparison_mode == "moving_avg":
            recent = [h["value"] for h in history[-self.window_size :]]
            comparison_value = sum(recent) / len(recent)
            mode_label = f"moving avg (n={len(recent)})"
        else:
            raise ValueError(f"Invalid comparison_mode: {self.comparison_mode}")
        
        # Calculate relative change
        if comparison_value == 0:
            # Avoid division by zero
            if value != 0:
                pct_change = float("inf")
            else:
                pct_change = 0.0
        else:
            pct_change = abs((value - comparison_value) / comparison_value) * 100
        
        # Record current value for next comparison
        if self.record_value:
            self.storage.record_metric(task_name, metric_name, value, column)
        
        # Check threshold
        is_valid = pct_change <= self.max_change_pct
        
        if not is_valid:
            error_msg = (
                f"Relative change too large: {pct_change:.1f}% "
                f"(current={value}, {mode_label}={comparison_value}, "
                f"threshold={self.max_change_pct}%)"
            )
            return False, error_msg
        
        logger.debug(
            f"{metric_name}: {pct_change:.1f}% change "
            f"(current={value}, {mode_label}={comparison_value})"
        )
        
        return True, None
    
    def __repr__(self) -> str:
        return (
            f"RelativeChangeValidator(max_change={self.max_change_pct}%, "
            f"mode={self.comparison_mode})"
        )


# Example usage
if __name__ == "__main__":
    import tempfile
    
    print("Relative Change Validator Example")
    print("=" * 50)
    
    # Create temporary baseline file
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        baseline_path = f.name
    
    validator = RelativeChangeValidator(
        max_change_pct=10.0,
        baseline_path=baseline_path,
        comparison_mode="previous",
    )
    
    # Simulate multiple runs
    test_values = [100, 105, 110, 108, 115, 130]  # Last one exceeds 10% change
    
    print(f"\nSimulating {len(test_values)} runs with 10% threshold:")
    print()
    
    context = {
        "task_name": "test_task",
        "metric_name": "row_count",
        "column": None,
    }
    
    for i, value in enumerate(test_values, 1):
        is_valid, error = validator.validate(value, context)
        status = "✓ PASS" if is_valid else "✗ FAIL"
        print(f"Run {i}: value={value:>3} → {status}")
        if error:
            print(f"        {error}")
    
    print()
    print(f"Baseline data saved to: {baseline_path}")
    print()
    print("Integration with Quivra:")
    print("  Add to your config.yaml validators section")
    print("  See docstring for configuration examples")
```

## Testing Strategy

1. **Unit tests**: Test calculation logic with mock storage
2. **Integration tests**: Test with real baseline file
3. **Edge cases**: Zero values, first run, missing history
4. **Mode testing**: Test all comparison modes

## Success Criteria

- [ ] Validator detects changes exceeding threshold
- [ ] Baseline storage works correctly (save/load)
- [ ] All comparison modes work (previous, baseline, moving_avg)
- [ ] First run establishes baseline without failing
- [ ] Clear error messages with context
- [ ] Comprehensive docstrings and examples
- [ ] Example config in file header

## Use Cases

1. **Data quality monitoring**: Detect sudden changes in row counts
2. **Drift detection**: Monitor null percentages over time
3. **Regression testing**: Ensure metrics stay within bounds
4. **Anomaly detection**: Alert on significant deviations

## Future Enhancements

- Persistent storage backends (database, S3)
- Statistical significance tests
- Configurable alert channels (email, Slack)
- Visualization of metric history
- Multi-environment baselines

## References

- Quivra validator system: `src/quivra/validation/base.py`
- Validator registry: `src/quivra/validation/registry.py`
- Built-in validators: `src/quivra/validation/builtin_validators.py`
