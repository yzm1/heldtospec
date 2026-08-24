import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_quivra_cli(*args, env=None, cwd=None):
    cmd = [sys.executable, "-m", "quivra"] + list(args)
    # Merge env
    run_env = os.environ.copy()
    run_env["PYTHONIOENCODING"] = "utf-8"
    run_env["NO_COLOR"] = "1"
    if env:
        run_env.update(env)

    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", env=run_env, cwd=cwd
    )
    return result


def test_custom_metric_execution(tmp_path):
    # 1. Create custom metric file
    metric_file = tmp_path / "my_custom_metrics.py"
    metric_file.write_text("""
from quivra.registry import register

@register(description="Returns 42")
def my_custom_metric(data):
    return 42
""")

    # 2. Create data file
    data_file = tmp_path / "data.csv"
    data_file.write_text("col1\n1\n2\n3")

    # 3. Create config file
    config_file = tmp_path / "config.yaml"
    escaped_data = str(data_file).replace("\\", "/")
    config_file.write_text(f"""
metric_packages:
  - my_custom_metrics

data_sources:
  - name: ds1
    files:
      - alias: f1
        path: "{escaped_data}"

analysis_tasks:
  - name: task1
    dataset: ds1
    view: columns
    default_metrics:
      - my_custom_metric
""")

    # 4. Run CLI
    # Add tmp_path to PYTHONPATH so my_custom_metrics can be imported
    env = {"PYTHONPATH": str(tmp_path) + os.pathsep + os.environ.get("PYTHONPATH", "")}

    result = run_quivra_cli("-c", str(config_file), "--format", "json", env=env)

    assert result.returncode == 0, f"CLI failed: {result.stderr}"

    # 5. Verify output
    try:
        output = json.loads(result.stdout)
    except json.JSONDecodeError:
        pytest.fail(f"Failed to parse JSON output: {result.stdout}")

    # Find the result for my_custom_metric
    found = False
    for row in output:
        if row.get("metric") == "my_custom_metric":
            assert row.get("value") == 42
            found = True
            break

    assert found, (
        f"Custom metric result not found in output. Output: {json.dumps(output, indent=2)}\nStderr: {result.stderr}"
    )
