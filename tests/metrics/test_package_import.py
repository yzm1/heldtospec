"""`import heldtospec.metrics` must register every built-in metric.

The package's own comment said it existed to "ensure @register decorators are
executed when the 'metrics' package is imported", above a hand-written list of
modules that had drifted to 66 of the 82 metrics that exist::

    import heldtospec.metrics            -> 66 registered
    discover_and_load_all_metrics()  -> 82 registered

    missing: ResearchSourceUrlValidity, business_hours_check,
             column_order_check, data_age_hours, duplicate_timestamps,
             freshness_check, gap_detection, ks_test, late_arriving_data,
             partition_balance, pearson_r, population_stability_index,
             primary_key_valid, research_source_hallucination_proxy,
             sequence_gaps, timestamp_ordering

`correlation`, `stats`, `table_checks` and `temporal` were simply absent, and
`network` was in the list but reached nothing, because `network/__init__.py`
is empty and the metrics live in `network/source_validation.py`.

The CLI never noticed because `discover_and_load_all_metrics` walks the
package instead of trusting the list - which is exactly why the list was free
to rot. These tests check the *relationship* between what is on disk and what
gets registered, so a metric module added tomorrow is covered without anyone
editing a list. This is the fifteenth hardcoded list in the audit that had
drifted from what the code knows.
"""

import subprocess
import sys

import pytest


def _in_a_fresh_interpreter(body: str) -> str:
    """Other tests import metrics for their own reasons, so the comparison has
    to happen somewhere nothing has imported anything yet."""
    result = subprocess.run(
        [sys.executable, "-c", body],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return result.stdout.strip().splitlines()[-1]


class TestThePackageImportsAllOfItself:
    def test_every_submodule_on_disk_is_imported(self):
        """Stated without naming any of them, so a new module is covered."""
        missing = _in_a_fresh_interpreter(
            "import pkgutil, sys\n"
            "import heldtospec.metrics as m\n"
            "found = [i.name for i in pkgutil.walk_packages(m.__path__, m.__name__ + '.')]\n"
            "print(sorted(n for n in found if n not in sys.modules))\n"
        )
        assert missing == "[]", f"on disk but not imported: {missing}"

    def test_the_package_import_registers_what_discovery_registers(self):
        both = _in_a_fresh_interpreter(
            "import heldtospec.metrics\n"
            "from heldtospec.registry import get_all_metadata\n"
            "def builtins():\n"
            "    return {name for name, metadata in get_all_metadata().items() "
            "if (getattr(metadata.callable, '__module__', None) or "
            "type(metadata.callable).__module__).startswith('heldtospec.metrics')}\n"
            "package = builtins()\n"
            "from heldtospec.metric_loader import discover_and_load_all_metrics\n"
            "discover_and_load_all_metrics()\n"
            "full = builtins()\n"
            "print((len(package), sorted(full - package)))\n"
        )
        count, only_after_discovery = eval(both)
        assert only_after_discovery == [], (
            f"registered only via discovery, not by importing the package: "
            f"{only_after_discovery}"
        )
        assert count > 0

    @pytest.mark.parametrize(
        "metric",
        [
            "timestamp_ordering",
            "primary_key_valid",
            "pearson_r",
            "ks_test",
            "population_stability_index",
            "research_source_hallucination_proxy",
        ],
    )
    def test_a_metric_from_each_missing_module_is_registered(self, metric):
        """One from each of the five modules that were absent."""
        import heldtospec.metrics  # noqa: F401
        from heldtospec.registry import get_all_metrics

        assert metric in get_all_metrics()

    def test_the_modules_are_still_reachable_as_attributes(self):
        """The old file bound each submodule as a package attribute; code
        outside may rely on `heldtospec.metrics.basic_stats` resolving."""
        import heldtospec.metrics

        for name in (
            "basic_stats",
            "completeness",
            "consistency_checks",
            "correlation",
            "cross_table",
            "distribution",
            "network",
            "schema_checks",
            "stability_checks",
            "stats",
            "string_checks",
            "table_checks",
            "temporal",
            "validity",
            "validity_checks",
        ):
            assert hasattr(heldtospec.metrics, name), (
                f"heldtospec.metrics.{name} is gone"
            )


class TestNoTwoModulesClaimTheSameMetricName:
    """Last import wins, silently, and the walk order is not something a config
    author can see.

    The first version of this test was **vacuous**: it read
    `get_all_metrics().items()` and grouped each name's `__module__`, but the
    registry keeps one entry per name, so every group had exactly one member
    and nothing could ever fail. It missed seven duplicates -
    `distribution.py` held byte-identical copies of all seven metrics in the
    corresponding half of `stats.py`, and `stats` won the alphabetical walk, so
    every definition in `distribution.py` was dead.

    `@register` did not warn, because it logs at DEBUG when a repeat carries
    *identical* metadata and only warns when it differs - two verbatim copies
    are precisely the case that stays quiet.

    So the check now reads the source with `ast` instead of the registry: what
    each module *claims*, not what survived.
    """

    def _claims_by_module(self):
        import ast
        import pathlib

        import heldtospec.metrics

        owners: dict[str, list[str]] = {}
        root = pathlib.Path(heldtospec.metrics.__file__).parent
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    continue
                decorated = any(
                    (isinstance(d, ast.Name) and d.id == "register")
                    or (
                        isinstance(d, ast.Call)
                        and isinstance(d.func, ast.Name)
                        and d.func.id == "register"
                    )
                    for d in node.decorator_list
                )
                if not decorated:
                    continue
                name = node.name
                if isinstance(node, ast.ClassDef):
                    for stmt in node.body:
                        if (
                            isinstance(stmt, ast.Assign)
                            and stmt.targets
                            and getattr(stmt.targets[0], "id", None) == "name"
                            and isinstance(stmt.value, ast.Constant)
                        ):
                            name = stmt.value.value
                            break
                owners.setdefault(name, []).append(path.name)
        return owners

    def test_the_scan_finds_a_realistic_number_of_metrics(self):
        """Guards the check below against passing because it found nothing."""
        assert len(self._claims_by_module()) > 50

    def test_no_name_is_claimed_by_two_modules(self):
        duplicates = {
            name: modules
            for name, modules in self._claims_by_module().items()
            if len(modules) > 1
        }
        assert not duplicates, duplicates

    def test_the_registry_agrees_with_the_source(self):
        """Every name the source claims must be the name that registered."""
        import heldtospec.metrics  # noqa: F401
        from heldtospec.registry import get_all_metrics

        registered = set(get_all_metrics())
        claimed = set(self._claims_by_module())
        assert claimed - registered == set(), claimed - registered


class TestTheDistributionShimStillResolves:
    """`distribution.py` is a re-export of `stats.py` now; the import path has
    to keep working for anyone who used it."""

    NAMES = [
        "ZeroVarianceCheck",
        "column_entropy",
        "column_kurtosis",
        "column_skewness",
        "correlation_bounds",
        "outlier_count",
        "percentile_bounds",
    ]

    @pytest.mark.parametrize("name", NAMES)
    def test_each_name_is_importable(self, name):
        import heldtospec.metrics.distribution as shim

        assert hasattr(shim, name)

    @pytest.mark.parametrize("name", NAMES)
    def test_it_is_the_same_object_stats_defines(self, name):
        import heldtospec.metrics.distribution as shim
        import heldtospec.metrics.stats as stats

        assert getattr(shim, name) is getattr(stats, name)

    def test_registry_restore_preserves_every_reexport_identity(self):
        """Clearing discovery state must not make compatibility imports stale."""
        import heldtospec.metrics.distribution as shim
        import heldtospec.metrics.stats as stats
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import clear_registry, get_all_metrics

        before = {name: getattr(stats, name) for name in self.NAMES}
        clear_registry()
        discover_and_load_all_metrics()

        assert len(get_all_metrics()) > 50
        assert {name: getattr(stats, name) for name in self.NAMES} == before
        assert all(getattr(shim, name) is before[name] for name in self.NAMES)

    def test_importing_the_package_registers_nothing_twice(self):
        """The duplication was invisible because identical metadata logs at
        DEBUG; a differing copy is what finally warned."""
        import subprocess
        import sys

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import logging; logging.basicConfig(level=logging.WARNING)\n"
                "import heldtospec.metrics",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert "Re-registering" not in result.stderr, result.stderr[-600:]
