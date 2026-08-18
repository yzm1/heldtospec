"""`import quivra.metrics` must register every built-in metric.

The package's own comment said it existed to "ensure @register decorators are
executed when the 'metrics' package is imported", above a hand-written list of
modules that had drifted to 66 of the 82 metrics that exist::

    import quivra.metrics            -> 66 registered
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
            "import quivra.metrics as m\n"
            "found = [i.name for i in pkgutil.walk_packages(m.__path__, m.__name__ + '.')]\n"
            "print(sorted(n for n in found if n not in sys.modules))\n"
        )
        assert missing == "[]", f"on disk but not imported: {missing}"

    def test_the_package_import_registers_what_discovery_registers(self):
        both = _in_a_fresh_interpreter(
            "import quivra.metrics\n"
            "from quivra.registry import get_all_metrics\n"
            "package = set(get_all_metrics())\n"
            "from quivra.metric_loader import discover_and_load_all_metrics\n"
            "discover_and_load_all_metrics()\n"
            "full = set(get_all_metrics())\n"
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
        import quivra.metrics  # noqa: F401
        from quivra.registry import get_all_metrics

        assert metric in get_all_metrics()

    def test_the_modules_are_still_reachable_as_attributes(self):
        """The old file bound each submodule as a package attribute; code
        outside may rely on `quivra.metrics.basic_stats` resolving."""
        import quivra.metrics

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
            assert hasattr(quivra.metrics, name), f"quivra.metrics.{name} is gone"


class TestNoTwoModulesClaimTheSameMetricName:
    """Last import wins, silently, if two do - and the walk order is not
    something a config author can see."""

    def test_each_registered_name_comes_from_one_module(self):
        import inspect

        import quivra.metrics  # noqa: F401
        from quivra.registry import get_all_metrics

        by_module: dict[str, list[str]] = {}
        for name, func in get_all_metrics().items():
            module = getattr(inspect.unwrap(func), "__module__", "?")
            by_module.setdefault(name, []).append(module)
        assert not [n for n, mods in by_module.items() if len(set(mods)) > 1]
