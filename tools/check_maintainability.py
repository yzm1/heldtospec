"""Enforce reviewable Python module and function boundaries."""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_MODULE_LINES = 900
MAX_FUNCTION_LINES = 180
MAX_FUNCTION_BRANCHES = 35

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.BoolOp,
    ast.IfExp,
    ast.Match,
    ast.comprehension,
)


@dataclass(frozen=True, order=True)
class Violation:
    path: Path
    line: int
    message: str

    def render(self, root: Path) -> str:
        try:
            display_path = self.path.relative_to(root)
        except ValueError:
            display_path = self.path
        return f"{display_path}:{self.line}: {self.message}"


def _python_files(targets: list[Path]) -> list[Path]:
    files: set[Path] = set()
    for target in targets:
        if target.is_file() and target.suffix == ".py":
            files.add(target)
        elif target.is_dir():
            files.update(target.rglob("*.py"))
    return sorted(files)


def _function_violations(path: Path, tree: ast.AST) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        lines = (node.end_lineno or node.lineno) - node.lineno + 1
        if lines > MAX_FUNCTION_LINES:
            violations.append(
                Violation(
                    path,
                    node.lineno,
                    f"function {node.name!r} has {lines} lines "
                    f"(maximum {MAX_FUNCTION_LINES})",
                )
            )
        branches = sum(isinstance(child, _BRANCH_NODES) for child in ast.walk(node))
        if branches > MAX_FUNCTION_BRANCHES:
            violations.append(
                Violation(
                    path,
                    node.lineno,
                    f"function {node.name!r} has {branches} structural branch "
                    f"nodes (maximum {MAX_FUNCTION_BRANCHES})",
                )
            )
    return violations


def inspect_file(path: Path) -> list[Violation]:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as error:
        line = error.lineno if isinstance(error, SyntaxError) else 1
        return [Violation(path, line or 1, f"cannot inspect file: {error}")]

    violations: list[Violation] = []
    module_lines = len(source.splitlines())
    if module_lines > MAX_MODULE_LINES:
        violations.append(
            Violation(
                path,
                1,
                f"module has {module_lines} lines (maximum {MAX_MODULE_LINES})",
            )
        )
    violations.extend(_function_violations(path, tree))
    return violations


def default_targets(repo_root: Path) -> list[Path]:
    targets = [repo_root / "src"]
    targets.extend(sorted((repo_root / "packages").glob("*/src")))
    return targets


def scan(targets: list[Path]) -> list[Violation]:
    return sorted(
        violation for path in _python_files(targets) for violation in inspect_file(path)
    )


def main(argv: list[str]) -> int:
    repo_root = Path(__file__).resolve().parent.parent
    targets = [Path(raw).resolve() for raw in argv[1:]]
    violations = scan(targets or default_targets(repo_root))
    if violations:
        print("Maintainability limits exceeded:", file=sys.stderr)
        for violation in violations:
            print(violation.render(repo_root), file=sys.stderr)
        return 1
    print("Maintainability limits passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
