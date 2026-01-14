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
from quivra.validation.validators import ValidationOutcome, register_validator


class BaselineStorage:
    """Simple JSON-based storage for baseline metrics."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, Any]:
        """Load baseline data from file."""
        if not self.path.exists() or self.path.stat().st_size == 0:
            return {"version": "1.0", "metrics": {}, "history": []}

        with open(self.path) as f:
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
class RelativeChangeValidator:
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

    @property
    def name(self) -> str:
        return "relative_change"

    def validate(
        self, metric_name: str, value: Any, context: dict[str, Any]
    ) -> ValidationOutcome:
        """Validate that value hasn't changed too much from baseline.

        Args:
            metric_name: Name of the metric being validated
            value: Current metric value
            context: Validation context (task_name, column, etc.)

        Returns:
            ValidationOutcome with status and details
        """
        task_name = context.get("task_name", "unknown")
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
            return ValidationOutcome.passed("Baseline established")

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
        if pct_change <= self.max_change_pct:
            logger.debug(
                f"{metric_name}: {pct_change:.1f}% change "
                f"(current={value}, {mode_label}={comparison_value})"
            )
            return ValidationOutcome.passed(
                f"{pct_change:.1f}% change (threshold={self.max_change_pct}%)"
            )

        # Failed validation
        return ValidationOutcome.failed(
            f"Relative change too large: {pct_change:.1f}% "
            f"(threshold={self.max_change_pct}%)",
            expected=f"<= {self.max_change_pct}% from {mode_label}",
            actual=f"{pct_change:.1f}% (current={value}, {mode_label}={comparison_value})",
        )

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
    print()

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

    print(f"Simulating {len(test_values)} runs with 10% threshold:")
    print()

    context = {
        "task_name": "test_task",
        "column": None,
    }

    for i, value in enumerate(test_values, 1):
        outcome = validator.validate("row_count", value, context)
        status = "✓ PASS" if outcome.status.value == "passed" else "✗ FAIL"
        print(f"Run {i}: value={value:>3} → {status}")
        if outcome.message and outcome.status.value != "passed":
            print(f"        {outcome.message}")
    print(f"Baseline data saved to: {baseline_path}")
    print()
    print("Configuration Example:")
    print("-" * 50)
    print("""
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
          max_change_pct: 10.0
          baseline_path: .quivra/baselines.json
          comparison_mode: previous
          
      column_null_percentage:
        type: relative_change
        params:
          max_change_pct: 5.0
          baseline_path: .quivra/baselines.json
          comparison_mode: moving_avg
          window_size: 10
    """)

    print()
    print("Usage:")
    print("  1. Copy this file to your project")
    print("  2. Import it to register the validator:")
    print("     from custom_validators import drift")
    print("  3. Add validator config to your analysis tasks")
    print("  4. Run: quivra -c config.yaml")
    print("  5. First run establishes baseline")
    print("  6. Subsequent runs validate against baseline")
