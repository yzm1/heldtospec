"""Regression tests for the blocking structural maintainability gate."""

import importlib.util
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "check_maintainability.py"

spec = importlib.util.spec_from_file_location("check_maintainability", TOOL)
assert spec and spec.loader
maintainability = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = maintainability
spec.loader.exec_module(maintainability)


def _inspect(tmp_path: Path, source: str):
    target = tmp_path / "probe.py"
    target.write_text(source, encoding="utf-8")
    return maintainability.inspect_file(target)


def test_repository_source_satisfies_the_limits():
    result = subprocess.run(
        [sys.executable, str(TOOL)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "passed" in result.stdout.lower()


def test_oversized_module_is_rejected(tmp_path):
    source = "\n" * maintainability.MAX_MODULE_LINES + "x = 1\n"
    violations = _inspect(tmp_path, source)
    assert any("module has" in violation.message for violation in violations)


def test_oversized_function_is_rejected(tmp_path):
    body = "\n".join(f"    value_{index} = {index}" for index in range(180))
    violations = _inspect(tmp_path, f"def too_long():\n{body}\n")
    assert any(
        "function 'too_long' has" in violation.message for violation in violations
    )


def test_branch_heavy_function_is_rejected(tmp_path):
    body = "\n".join(
        f"    if value == {index}:\n        return {index}" for index in range(36)
    )
    violations = _inspect(tmp_path, f"def too_branchy(value):\n{body}\n")
    assert any("structural branch" in violation.message for violation in violations)


def test_small_function_passes(tmp_path):
    assert not _inspect(tmp_path, "def focused(value):\n    return value + 1\n")


def test_syntax_errors_fail_closed(tmp_path):
    violations = _inspect(tmp_path, "def broken(:\n")
    assert len(violations) == 1
    assert "cannot inspect file" in violations[0].message
