"""Every `:::` in the docs must name a module that actually imports.

`docs/api/metrics.md` pointed at a top-level `metrics` package that has not
existed since the code moved under `quivra/`, and `mkdocs.yml` listed a
`src/metrics` path for it that is not a directory. The whole documentation
build aborted on it - not a degraded page, a hard failure::

    ERROR - mkdocstrings: With sys.path = ['/workspaces/quivra/src', ...],
            accessing 'metrics' raises ModuleNotFoundError: No module named 'metrics'
    ERROR - Error reading page 'api/metrics.md':
    ERROR - Could not collect 'metrics.stats'
    Aborted with a BuildError!

Six references were broken and one (`::: quivra.registry.register`, the first
one on the page) was correct, which is why nobody noticed the file was half
migrated.

The check is deliberately cheaper than a real `mkdocs build`: it walks the
markdown and imports what it finds, so it fails in a second rather than
needing the docs toolchain installed.
"""

import importlib
import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[2] / "docs"
REFERENCE = re.compile(r"^:::\s+(\S+)", re.MULTILINE)


def _references() -> list[tuple[Path, str]]:
    found = []
    for path in sorted(DOCS.rglob("*.md")):
        # MkDocs deliberately excludes proposals and archived material. Those
        # files describe historical or prospective APIs and must not be held
        # to the current public surface.
        if {"plans", "archive"}.intersection(path.relative_to(DOCS).parts):
            continue
        for target in REFERENCE.findall(path.read_text(encoding="utf-8")):
            found.append((path, target))
    return found


def _module_of(target: str) -> str:
    """`quivra.registry.register` documents a function - the module is its parent."""
    try:
        importlib.import_module(target)
        return target
    except ModuleNotFoundError:
        return target.rsplit(".", 1)[0]


def _documented_members() -> list[tuple[Path, str, str]]:
    """Return explicit mkdocstrings ``members:`` entries, not filter lists."""
    found = []
    for path, target in _references():
        lines = path.read_text(encoding="utf-8").splitlines()
        marker = f"::: {target}"
        start = next(i for i, line in enumerate(lines) if line.strip() == marker)
        for index in range(start + 1, len(lines)):
            line = lines[index]
            if line.startswith(":::") or (line and not line[0].isspace()):
                break
            if line.strip() != "members:":
                continue
            indent = len(line) - len(line.lstrip())
            for member_line in lines[index + 1 :]:
                member_indent = len(member_line) - len(member_line.lstrip())
                if member_line.strip() and member_indent <= indent:
                    break
                match = re.match(r"^\s*-\s+([A-Za-z_]\w*)\s*$", member_line)
                if match:
                    found.append((path, target, match.group(1)))
            break
    return found


def _resolve(target: str):
    parts = target.split(".")
    for split_at in range(len(parts), 0, -1):
        try:
            value = importlib.import_module(".".join(parts[:split_at]))
        except ModuleNotFoundError:
            continue
        for part in parts[split_at:]:
            value = getattr(value, part)
        return value
    raise ModuleNotFoundError(target)


class TestEveryMkdocstringsReferenceResolves:
    def test_the_docs_contain_references_at_all(self):
        """Guard: this suite is discovery-based and must not pass vacuously."""
        assert len(_references()) >= 6, "found no ::: references to check"

    @pytest.mark.parametrize(
        "path,target", _references(), ids=lambda v: str(v).split("/")[-1]
    )
    def test_the_target_imports(self, path, target):
        module = _module_of(target)
        try:
            importlib.import_module(module)
        except ImportError as exc:
            pytest.fail(
                f"{path.relative_to(DOCS.parent)} references '{target}', but "
                f"importing '{module}' fails: {exc}"
            )

    def test_no_reference_uses_the_pre_migration_top_level_path(self):
        """`metrics.x` rather than `quivra.metrics.x` - the exact defect."""
        stale = [
            (str(p.relative_to(DOCS.parent)), t)
            for p, t in _references()
            if t.split(".")[0] not in ("quivra",)
        ]
        assert not stale, f"references outside the quivra package: {stale}"

    @pytest.mark.parametrize(
        "path,target,member",
        _documented_members(),
        ids=lambda value: str(value).split("/")[-1],
    )
    def test_explicit_member_exists(self, path, target, member):
        owner = _resolve(target)
        assert hasattr(owner, member), (
            f"{path.relative_to(DOCS.parent)} asks mkdocstrings to render "
            f"'{target}.{member}', but that member does not exist"
        )


class TestTheMkdocsPathsExist:
    def test_every_configured_path_is_a_directory(self):
        """`src/metrics` was listed and is not a directory, so mkdocstrings
        silently dropped it and then could not find the package."""
        root = DOCS.parent
        config = (root / "mkdocs.yml").read_text(encoding="utf-8")
        match = re.search(r"^\s*paths:\s*\[([^\]]*)\]", config, re.MULTILINE)
        assert match, "no `paths:` entry found in mkdocs.yml"
        entries = [p.strip() for p in match.group(1).split(",") if p.strip()]
        assert entries, "mkdocs.yml declares an empty `paths:`"
        missing = [p for p in entries if not (root / p).is_dir()]
        assert not missing, f"mkdocs.yml paths that are not directories: {missing}"


class TestTheValidityChecksShim:
    """The docs render the 'Validity Checks' section from the shim, so the
    shim carrying every name is what makes that section non-empty."""

    def test_every_exported_name_is_importable_from_the_shim(self):
        import quivra.metrics.validity_checks as shim

        missing = [n for n in shim.__all__ if not hasattr(shim, n)]
        assert not missing, f"in __all__ but not importable: {missing}"

    def test_the_shim_matches_the_package_it_re_exports(self):
        import quivra.metrics.validity as package
        import quivra.metrics.validity_checks as shim

        assert set(shim.__all__) == set(package.__all__)

    def test_the_shim_carries_no_unused_imports(self):
        """Five dead `typing` imports survived the 807-line split. F401 is
        globally ignored (see IC-73), so ruff would not have said so."""
        import ast

        source = Path(quivra_shim_path()).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = {
            (alias.asname or alias.name).split(".")[0]
            for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        import quivra.metrics.validity_checks as shim

        unused = sorted(imported - set(shim.__all__))
        assert not unused, f"imported but neither used nor re-exported: {unused}"


def quivra_shim_path() -> str:
    import quivra.metrics.validity_checks as shim

    return shim.__file__
