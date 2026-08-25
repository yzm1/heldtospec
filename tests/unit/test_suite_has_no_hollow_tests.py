"""No test may be a name with nothing behind it.

`tests/unit/test_ingest_helpers.py` held three functions whose entire bodies
were `pass`, under a module-level `pytestmark = pytest.mark.skip` reading
"Skipping _apply_data_path unit tests - covered by integration". Every run
reported

    SKIPPED [3] tests/unit/test_ingest_helpers.py

which reads like real coverage deliberately deferred. It was not: the bodies
were empty, so unskipping them would have tested nothing, and the reason was
inaccurate too - `_apply_data_path` is covered by `test_ingest_data_path.py`,
a sibling *unit* file with the same three test names and working bodies. The
file was a superseded stub that nobody deleted, and the suite counted it as
three deferred tests.

These two checks are cheap and would have caught it the day it was left behind.
"""

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = REPO_ROOT / "tests"


def _test_files() -> list[str]:
    """Every `.py` under `tests/`, taken from the filesystem.

    Deliberately not `git ls-files`: pytest collects whatever is on disk, so a
    file that is untracked - or staged for deletion but still present - is
    still collected and still counted. Enumerating from git would leave exactly
    that gap, and this test exists to close gaps of that shape.
    """
    return sorted(
        str(path.relative_to(REPO_ROOT))
        for path in TESTS_DIR.rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _collected_tests(tree: ast.Module):
    """Module-level test functions and direct methods of Test* classes.

    Deliberately not `ast.walk`: a helper named `test_*` nested inside a real
    test is not itself collected, and counting it produces false positives.
    """
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test"):
                yield node
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if member.name.startswith("test"):
                        yield member


def _body_is_empty(node) -> bool:
    """True when the body is only a docstring and/or `pass`/`...`."""
    for statement in node.body:
        if isinstance(statement, ast.Pass):
            continue
        if isinstance(statement, ast.Expr) and isinstance(
            statement.value, ast.Constant
        ):
            # a docstring, or a bare `...`
            continue
        return False
    return True


@pytest.mark.parametrize("relative", _test_files())
def test_no_collected_test_has_an_empty_body(relative):
    tree = ast.parse((REPO_ROOT / relative).read_text(encoding="utf-8"))
    hollow = [node.name for node in _collected_tests(tree) if _body_is_empty(node)]
    assert not hollow, (
        f"{relative} declares tests with no body: {hollow}. A name with nothing "
        "behind it is counted by the suite and proves nothing."
    )


@pytest.mark.parametrize("relative", _test_files())
def test_no_module_is_skipped_unconditionally(relative):
    """`pytest.mark.skipif` and a conditional `pytest.skip(...)` are fine - they
    describe an environment. A bare `pytest.mark.skip` at module level disables
    a file forever while it keeps reporting a skip count."""
    tree = ast.parse((REPO_ROOT / relative).read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            continue
        source = ast.unparse(node.value)
        assert "mark.skip(" not in source.replace("mark.skipif(", ""), (
            f"{relative} is skipped unconditionally at module level: {source}"
        )
