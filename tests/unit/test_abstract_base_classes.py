"""An abstract base class nobody implements is a promise the code does not keep.

`migrate/base.py` defined `MigrationTool(ABC)` with an abstract
`convert(source) -> dict`. Nothing subclassed it, nothing imported it, and the
one thing that *is* a migration tool - `GXParser` - neither inherited from it
nor had a `convert` method at all, because migrate/gx is factored as two steps
(parse -> specs, then specs -> config) rather than the single call the ABC
described. The abstraction was written from a plan before the code existed and
never matched what got built.

An audit in 2026-08 had already listed the file as having "zero external
references" and it survived anyway, so this is a test rather than another note.

Scanned across the whole package, it was the only one:

    AnomalyDetector      impls=3
    ManagedResource      impls=6
    Migration            impls=2
    MigrationTool        impls=0   <-- the defect
    Scope                impls=9
    ValidationFormatter  impls=3

The scan is deliberately syntactic (ast, not imports) so it cannot be fooled by
which modules happen to have been imported when it runs - `__subclasses__()` is
empty until the subclass module is loaded, which made an earlier version of
this check report four false positives.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
TESTS = ROOT / "tests"


def _declares_abstract_method(node: ast.ClassDef) -> bool:
    for child in node.body:
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in child.decorator_list:
            name = getattr(decorator, "id", None) or getattr(decorator, "attr", None)
            if name == "abstractmethod":
                return True
    return False


def _base_names(node: ast.ClassDef) -> set[str]:
    names = set()
    for base in node.bases:
        name = getattr(base, "id", None) or getattr(base, "attr", None)
        if name:
            names.add(name)
    return names


def _classes(root: Path):
    for path in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                yield path, node


def _abstract_bases() -> dict[str, Path]:
    return {
        node.name: path
        for path, node in _classes(SRC)
        if _declares_abstract_method(node)
    }


def _implementation_counts() -> dict[str, int]:
    counts = dict.fromkeys(_abstract_bases(), 0)
    for root in (SRC, TESTS):
        for _, node in _classes(root):
            for base in _base_names(node) & counts.keys():
                counts[base] += 1
    return counts


class TestNoAbstractBaseClassIsUnimplemented:
    def test_the_scan_finds_abstract_bases_at_all(self):
        """Guard: this check is discovery-based and must not pass vacuously."""
        found = _abstract_bases()
        assert len(found) >= 5, f"only found {sorted(found)} - the scan is broken"

    def test_the_scan_finds_implementations_at_all(self):
        """Guard: a scan that counts zero for everything would also pass the
        real test if the real test were written the other way round."""
        counts = _implementation_counts()
        assert any(n > 0 for n in counts.values()), counts

    def test_every_abstract_base_has_an_implementation(self):
        counts = _implementation_counts()
        bases = _abstract_bases()
        orphans = {
            name: str(bases[name].relative_to(ROOT))
            for name, count in counts.items()
            if count == 0
        }
        assert not orphans, (
            f"abstract base classes with no implementation anywhere: {orphans}. "
            "Either implement it, or delete it - an unimplemented ABC advertises "
            "an extension point that does not exist."
        )

    def test_migrate_base_is_gone(self):
        """The specific module this test was written for."""
        assert not (SRC / "quivra" / "migrate" / "base.py").exists()

    def test_the_migrate_package_still_imports(self):
        """Deleting a module must not break the package around it."""
        import quivra.migrate
        import quivra.migrate.gx
        from quivra.migrate.gx.parser import GXParser

        assert GXParser is not None
