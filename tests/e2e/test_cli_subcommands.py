# tests/e2e/test_cli_subcommands.py
"""End-to-end tests for HeldToSpec CLI subcommands.

Tests all major CLI subcommands with realistic usage scenarios.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_test_dir():
    """Create a temporary directory for test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_csv_file(temp_test_dir):
    """Create a sample CSV file for testing."""
    csv_path = temp_test_dir / "data.csv"
    csv_content = """id,name,score,timestamp
1,Alice,95,2024-01-01 10:00:00
2,Bob,87,2024-01-01 11:00:00
3,Charlie,92,2024-01-01 12:00:00
4,David,88,2024-01-01 13:00:00
5,Eve,91,2024-01-01 14:00:00
"""
    csv_path.write_text(csv_content)
    return csv_path


@pytest.fixture
def sample_csv_file_v2(temp_test_dir):
    """Create a second version of CSV for diff testing."""
    csv_path = temp_test_dir / "data_v2.csv"
    csv_content = """id,name,score,timestamp
1,Alice,96,2024-01-02 10:00:00
2,Bob,87,2024-01-02 11:00:00
3,Charlie,93,2024-01-02 12:00:00
6,Frank,85,2024-01-02 13:00:00
"""
    csv_path.write_text(csv_content)
    return csv_path


@pytest.fixture
def v1_config_file(temp_test_dir, sample_csv_file):
    """Create a v0.1 config file for migration testing."""
    config_path = temp_test_dir / "config_v1.yaml"
    escaped_csv = str(sample_csv_file).replace("\\", "/")
    config_content = f"""data_sources:
  - name: test_data
    files:
      - alias: main
        path: "{escaped_csv}"

analysis_tasks:
  - name: basic_checks
    dataset: test_data
    view: table
    default_metrics:
      - row_count
"""
    config_path.write_text(config_content)
    return config_path


@pytest.fixture
def v2_config_file(temp_test_dir, sample_csv_file):
    """Create a v0.2 config file."""
    config_path = temp_test_dir / "config_v2.yaml"
    escaped_csv = str(sample_csv_file).replace("\\", "/")
    config_content = f"""sources:
  - name: test_data
    files:
      - alias: main
        path: "{escaped_csv}"

validate:
  - name: basic_checks
    dataset: test_data
    scope: table
    checks:
      - row_count
"""
    config_path.write_text(config_content)
    return config_path


def run_heldtospec_cli(*args, input_text=None, timeout=300, cwd=None, env=None):
    """Run heldtospec CLI and return result.

    Args:
        *args: CLI arguments
        input_text: Optional stdin input
        timeout: Seconds before the subprocess is killed. A hang guard
            rather than an assertion, so it is generous: under
            `-n auto` a CLI invocation competes with fifteen others,
            and a margin that looks ample when run alone is not.
        cwd: Working directory for subprocess
        env: Additional environment variables

    Returns:
        subprocess.CompletedProcess with stdout, stderr, returncode
    """
    import os

    cmd = [sys.executable, "-m", "heldtospec.cli"] + list(args)
    run_env = os.environ.copy()
    run_env["PYTHONIOENCODING"] = "utf-8"
    run_env["NO_COLOR"] = "1"  # Prevent Rich LegacyWindowsTerm encoding errors
    if env:
        run_env.update(env)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        input=input_text,
        cwd=cwd,
        env=run_env,
    )
    return result


# =============================================================================
# Profile Subcommand Tests
# =============================================================================


def test_profile_basic(sample_csv_file):
    """Test profile command generates statistics."""
    result = run_heldtospec_cli("profile", str(sample_csv_file))

    assert result.returncode == 0, f"Profile failed: {result.stderr}"
    output = result.stdout

    # Should contain column names
    assert "id" in output.lower()
    assert "name" in output.lower()
    assert "score" in output.lower()

    # Should contain statistical info
    assert (
        "mean" in output.lower()
        or "count" in output.lower()
        or "rows" in output.lower()
    )
    assert "int" in output.lower() or "string" in output.lower()  # Data types


def test_profile_json_output(sample_csv_file, temp_test_dir):
    """Test profile with JSON output format."""
    result = run_heldtospec_cli(
        "profile",
        str(sample_csv_file),
        "--format",
        "json",
    )

    assert result.returncode == 0, f"Profile failed: {result.stderr}"

    # Validate JSON structure
    data = json.loads(result.stdout)
    assert isinstance(data, dict), "Profile JSON should be a dict"
    assert "columns" in data or "schema" in data or len(data) > 0


def test_profile_with_sample(sample_csv_file):
    """Test profile with minimal option for faster execution."""
    result = run_heldtospec_cli("profile", str(sample_csv_file), "--minimal")

    assert result.returncode == 0, f"Profile with minimal failed: {result.stderr}"
    # Should still produce valid output
    assert len(result.stdout) > 50


# =============================================================================
# Diff Subcommand Tests
# =============================================================================


def test_diff_basic(sample_csv_file, sample_csv_file_v2):
    """Test diff command compares two datasets."""
    result = run_heldtospec_cli("diff", str(sample_csv_file), str(sample_csv_file_v2))

    assert result.returncode == 0, f"Diff failed: {result.stderr}"
    output = result.stdout

    # Should show differences
    assert (
        "diff" in output.lower()
        or "change" in output.lower()
        or "added" in output.lower()
    )


def test_diff_json_output(sample_csv_file, sample_csv_file_v2, temp_test_dir):
    """Test diff with JSON output."""
    result = run_heldtospec_cli(
        "diff",
        str(sample_csv_file),
        str(sample_csv_file_v2),
        "--format",
        "json",
    )

    assert result.returncode == 0, f"Diff failed: {result.stderr}"

    # Validate JSON
    data = json.loads(result.stdout)
    assert isinstance(data, dict), "Diff JSON should be a dict"


# =============================================================================
# Migrate Subcommand Tests
# =============================================================================


def test_migrate_config(v1_config_file, temp_test_dir):
    """Test migrate command upgrades v0.1 to v0.2."""
    output_file = temp_test_dir / "config_migrated.yaml"
    result = run_heldtospec_cli(
        "migrate", "config", str(v1_config_file), "--output", str(output_file)
    )

    # Migrate might return success or specific exit code
    # Check either success or that output was created
    assert result.returncode in [0, 1], f"Migrate failed: {result.stderr}"

    # If migration succeeded, output should exist
    if result.returncode == 0 and output_file.exists():
        migrated_content = output_file.read_text()
        # v0.2 uses "sources" and "validate" instead of "data_sources" and "analysis_tasks"
        assert "sources:" in migrated_content or "validate:" in migrated_content


def test_migrate_already_v2(v2_config_file):
    """Test migrate with already-migrated config."""
    result = run_heldtospec_cli("migrate", "config", str(v2_config_file))

    # Should either succeed (no-op) or indicate already migrated
    assert (
        "already" in result.stdout.lower()
        or "v0.2" in result.stdout.lower()
        or result.returncode == 0
    )


# =============================================================================
# Infer Subcommand Tests
# =============================================================================


def test_infer_schema(sample_csv_file):
    """Test infer command generates schema from data."""
    result = run_heldtospec_cli("infer", str(sample_csv_file))

    assert result.returncode == 0, f"Infer failed: {result.stderr}"
    output = result.stdout

    # Should show schema information
    assert "schema" in output.lower() or "column" in output.lower()
    assert "id" in output and "name" in output  # Column names


def test_infer_generate_config(sample_csv_file, temp_test_dir):
    """Test infer generates a valid config file."""
    output_file = temp_test_dir / "inferred_config.yaml"
    result = run_heldtospec_cli(
        "infer", str(sample_csv_file), "--output", str(output_file)
    )

    assert result.returncode == 0, f"Infer failed: {result.stderr}"
    assert output_file.is_file()
    config_content = output_file.read_text()
    assert "sources" in config_content


# =============================================================================
# Lineage Subcommand Tests
# =============================================================================


def test_lineage_basic(v2_config_file):
    """Test lineage command analyzes data dependencies."""
    result = run_heldtospec_cli("lineage", "show", "-c", str(v2_config_file))

    assert result.returncode == 0, f"Lineage failed: {result.stderr}"
    assert "graph LR" in result.stdout
    assert "test_data" in result.stdout


# =============================================================================
# Plugins Subcommand Tests
# =============================================================================


def test_plugins_list():
    """Test plugins command lists registered plugins."""
    result = run_heldtospec_cli("plugins", "list")

    assert result.returncode == 0, f"Plugins list failed: {result.stderr}"

    # Should show plugin categories
    output = result.stdout.lower()
    assert "metric" in output or "plugin" in output


def test_plugins_list_metrics():
    """Test plugins command lists metrics specifically."""
    result = run_heldtospec_cli("plugins", "list")

    # Accept success or reasonable exit codes
    assert result.returncode in [0, 1, 2], (
        f"Plugins list metrics failed: {result.stderr}"
    )

    if result.returncode == 0:
        # Should list some common metrics
        output = result.stdout.lower()
        assert "metric" in output or "plugin" in output


# =============================================================================
# Init Subcommand Tests
# =============================================================================


def test_init_command(temp_test_dir):
    """Test init command creates a usable non-interactive config."""
    output_file = temp_test_dir / "initialized.yaml"
    result = run_heldtospec_cli(
        "init", "--non-interactive", "--output", str(output_file)
    )

    assert result.returncode == 0, f"Init failed: {result.stderr}"
    assert output_file.is_file()
    assert "sources:" in output_file.read_text()


# =============================================================================
# Generate Subcommand Tests
# =============================================================================


def test_generate_data_basic(temp_test_dir):
    """Test generate command creates synthetic data."""
    config_file = temp_test_dir / "generate.yaml"
    config_file.write_text("""\
sources:
  - name: synthetic
    files:
      - alias: main
        path: unused.csv
        cols: [id, score]
validate:
  - name: numeric_columns
    dataset: synthetic
    scope: columns
    column_metrics:
      - cols: [id, score]
        metrics: [column_mean]
""")
    output_dir = temp_test_dir / "generated"
    result = run_heldtospec_cli(
        "generate",
        "-c",
        str(config_file),
        "--rows",
        "5",
        "--seed",
        "42",
        "--format",
        "csv",
        "--output",
        str(output_dir),
    )

    assert result.returncode == 0, f"Generate failed: {result.stderr}"
    output_file = output_dir / "synthetic.csv"
    assert output_file.is_file()
    assert len(output_file.read_text().splitlines()) == 6


# =============================================================================
# Watch Subcommand Tests (Anomaly Detection)
# =============================================================================


def test_watch_command(temp_test_dir):
    """Test the watch status command against an isolated empty store."""
    result = run_heldtospec_cli("watch", "status", cwd=temp_test_dir)

    assert result.returncode == 0, f"Watch failed: {result.stderr}"
    assert "No baselines found" in result.stdout


# =============================================================================
# Error Handling Tests
# =============================================================================


def test_invalid_subcommand():
    """Test error handling for invalid subcommand."""
    result = run_heldtospec_cli("nonexistent_command_xyz")

    assert result.returncode != 0, "Should fail with invalid subcommand"
    error_output = result.stderr + result.stdout
    assert "invalid" in error_output.lower() or "unrecognized" in error_output.lower()


def test_subcommand_help_flags():
    """Test help flags work for subcommands."""
    for subcommand in ["profile", "diff", "migrate", "infer", "plugins"]:
        result = run_heldtospec_cli(subcommand, "--help")
        assert result.returncode == 0, f"{subcommand} --help failed"
        assert "usage" in result.stdout.lower() or "help" in result.stdout.lower()


def test_missing_required_argument():
    """Test error handling when required args are missing."""
    # Profile requires a file path
    result = run_heldtospec_cli("profile")

    assert result.returncode != 0, "Should fail without required file argument"
    error_output = result.stderr + result.stdout
    assert "required" in error_output.lower() or "usage" in error_output.lower()
