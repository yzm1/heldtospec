"""There is exactly one class named ExecutionPlan in shipped source."""

import ast
from pathlib import Path

from heldtospec.dry_run import PlanDiagnostic
from heldtospec.planning import ExecutionPlan

SRC = Path(__file__).resolve().parents[2] / "src" / "heldtospec"


def test_only_the_runtime_planner_defines_execution_plan():
    definitions = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if any(
            isinstance(node, ast.ClassDef) and node.name == "ExecutionPlan"
            for node in ast.walk(tree)
        ):
            definitions.append(path.relative_to(SRC).as_posix())

    assert definitions == ["planning.py"]


def test_dry_run_diagnostic_cannot_be_mistaken_for_the_runtime_plan():
    assert PlanDiagnostic is not ExecutionPlan
    assert "never an executable runtime plan" in PlanDiagnostic.__doc__
