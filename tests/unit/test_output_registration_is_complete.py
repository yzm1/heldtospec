"""Every output plugin module must be imported, or its `@register_output` never runs.

`output/__init__.py` imports its plugin modules by hand, one line each, purely
for the side effect of running their `@register_output(...)` decorators.
Nothing checks that list against the modules that actually define plugins, and
**it has already drifted once in this repo**. The 2026-08-12 audit recorded it:

    | `output/email.py`, `output/teams.py` | 313 stmts | `@register_output` never
    | runs - `output/__init__.py` doesn't import them. Registry confirmed:
    | ['csv','json','junit','parquet','prometheus','s3','slack','stdout','webhook']

Two whole output targets, 313 statements, unreachable from config - and the
only symptom was a name missing from a list nobody printed. That has since been
fixed (both are imported now, and both appear in `list_available()`), so the
tests below pass today. They exist so the next module cannot arrive the same
way, which is why they are written as a relationship between the package and
its own contents rather than as a snapshot of eleven names.

Verified to have teeth by deleting `email,` from the import list: the first two
tests fail.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "heldtospec" / "output"


def _modules_defining_plugins() -> dict[str, list[str]]:
    """{module stem: [registered names]} found syntactically, not by import."""
    found: dict[str, list[str]] = {}
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "id", None) == "register_output"
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                ):
                    found.setdefault(path.stem, []).append(decorator.args[0].value)
    return found


def _modules_imported_by_init() -> set[str]:
    tree = ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module is None:
            imported |= {alias.name for alias in node.names}
    return imported


class TestTheImportListMatchesTheModules:
    def test_the_scan_finds_plugin_modules_at_all(self):
        """Guard: a scan that finds nothing would pass every test below."""
        found = _modules_defining_plugins()
        assert len(found) >= 5, f"only found {sorted(found)} - the scan is broken"

    def test_every_module_defining_a_plugin_is_imported(self):
        missing = sorted(set(_modules_defining_plugins()) - _modules_imported_by_init())
        assert not missing, (
            f"these define @register_output but output/__init__.py does not import "
            f"them, so their plugins never register: {missing}"
        )

    def test_no_module_is_imported_for_no_reason(self):
        """The other direction - an import kept after its plugin was removed."""
        extra = sorted(_modules_imported_by_init() - set(_modules_defining_plugins()))
        assert not extra, f"imported for side effects it no longer has: {extra}"


class TestEveryDeclaredNameIsActuallyReachable:
    """The relationship that matters to a user: a name written in a config's
    `outputs:` block resolves to a class."""

    def test_every_name_in_the_source_is_in_the_registry(self):
        from heldtospec.output import output_registry

        declared = {
            name for names in _modules_defining_plugins().values() for name in names
        }
        available = set(output_registry.list_available())
        assert declared <= available, (
            f"declared but unregistered: {sorted(declared - available)}"
        )

    @pytest.mark.parametrize("name", ["email", "teams"])
    def test_the_two_that_had_gone_missing_are_reachable(self, name):
        from heldtospec.output import output_registry

        assert output_registry.get(name) is not None

    def test_every_registered_name_resolves_to_something_with_write(self):
        from heldtospec.output import output_registry

        for name in output_registry.list_available():
            target = output_registry.get(name)
            assert callable(getattr(target, "write", None)), f"{name} has no write()"

    def test_an_unknown_name_raises_and_says_what_is_available(self):
        from heldtospec.output import output_registry

        with pytest.raises(KeyError) as exc:
            output_registry.get("no_such_output")
        assert "Available" in str(exc.value)


class TestEntryPointDiscovery:
    """`load_plugins` had a fallback that could not run and would have crashed
    if it had::

        try:
            eps = entry_points(group="heldtospec.outputs")     # 3.10+ selection API
        except TypeError:
            eps = entry_points().get("heldtospec.outputs", [])  # "Python < 3.10"

    `requires-python` is `>=3.10`, so the `except` branch was unreachable on
    every supported interpreter - and on 3.12+ `EntryPoints` dropped the dict
    interface, so reaching it raised
    `AttributeError: 'EntryPoints' object has no attribute 'get'` instead of
    recovering. A fallback that turns a clear TypeError into a confusing
    AttributeError is worse than none.
    """

    def test_the_modern_selection_api_works_on_this_interpreter(self):
        """The property the removal rests on. If this ever fails, the fallback
        was load-bearing after all."""
        from importlib.metadata import entry_points

        assert entry_points(group="heldtospec.outputs") is not None

    def test_the_dict_interface_the_fallback_used_is_gone(self):
        """Why it could not have worked. Guarded rather than asserted from
        memory: on a Python where `.get` still exists this says so."""
        import sys
        from importlib.metadata import entry_points

        if sys.version_info < (3, 12):
            import pytest

            pytest.skip("EntryPoints kept the dict interface before 3.12")
        assert not hasattr(entry_points(), "get")

    def test_no_unreachable_fallback_remains(self):
        import inspect

        from heldtospec.output.registry import OutputRegistry

        source = inspect.getsource(OutputRegistry.load_plugins)
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert "except TypeError" not in code
        assert "discover_entry_points(" in code
        assert '"heldtospec.outputs"' in code

    def test_discovery_is_only_attempted_once(self):
        """`_plugins_loaded` guards it - a lookup must not re-scan every time."""
        from heldtospec.output.registry import OutputRegistry

        OutputRegistry.load_plugins()
        assert OutputRegistry._plugins_loaded is True

    def test_reregistering_the_exact_output_is_idempotent(self):
        from heldtospec.output.registry import OutputRegistry

        existing = OutputRegistry.get("json")
        OutputRegistry.register("json", existing)
        assert OutputRegistry.get("json") is existing

    def test_a_different_duplicate_requires_explicit_override(self):
        import pytest

        from heldtospec.errors import PluginRegistrationError
        from heldtospec.output.registry import OutputRegistry

        existing = OutputRegistry.get("json")

        class Replacement:
            def write(self, result, config):
                pass

        with pytest.raises(PluginRegistrationError, match="override=True"):
            OutputRegistry.register("json", Replacement)
        assert OutputRegistry.get("json") is existing
