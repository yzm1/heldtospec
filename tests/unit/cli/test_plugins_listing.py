"""`heldtospec plugins` must survive the descriptions it prints.

Metric descriptions come from `register(description=...)`, which is public API
for plugin authors, and were interpolated into Rich markup. A description like
"checks a[0] < b" crashed the command for everyone::

    MarkupError: closing tag '[/b]' at position 21 doesn't match any open tag

Loader extensions and output-target names come from third-party entry points
and were interpolated the same way.
"""

import io

import pytest
from rich.console import Console

import heldtospec.cli.plugins as plugins_mod
from heldtospec import registry
from heldtospec.metric_result import MetricResult

HOSTILE = "checks a[0] < b and a[/b]c"


@pytest.fixture
def rendered(monkeypatch):
    """Capture list_plugins output with a hostile metric registered."""
    saved = registry._REGISTRY.copy()
    registry._REGISTRY.clear()

    @registry.register(description=HOSTILE)
    def hostile_metric(df):
        return MetricResult(value=1)

    buf = io.StringIO()
    monkeypatch.setattr(
        plugins_mod,
        "Console",
        lambda *a, **k: Console(file=buf, width=250, no_color=True),
    )
    yield buf

    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


class TestHostileDescriptions:
    def test_listing_does_not_crash(self, rendered):
        plugins_mod.list_plugins()
        assert rendered.getvalue().strip()

    def test_verbose_listing_does_not_crash(self, rendered):
        plugins_mod.list_plugins(verbose=True)
        assert rendered.getvalue().strip()

    def test_the_description_is_shown_literally(self, rendered):
        """Not merely "no crash" - the text must survive intact."""
        plugins_mod.list_plugins()
        assert "a[/b]c" in rendered.getvalue()


class TestOrdinaryListingStillWorks:
    def test_loaders_are_listed(self, monkeypatch):
        buf = io.StringIO()
        monkeypatch.setattr(
            plugins_mod,
            "Console",
            lambda *a, **k: Console(file=buf, width=250, no_color=True),
        )
        plugins_mod.list_plugins(
            show_metrics=False, show_loaders=True, show_outputs=False
        )
        out = buf.getvalue()
        assert ".csv" in out and "built-in" in out

    def test_outputs_are_listed(self, monkeypatch):
        buf = io.StringIO()
        monkeypatch.setattr(
            plugins_mod,
            "Console",
            lambda *a, **k: Console(file=buf, width=250, no_color=True),
        )
        plugins_mod.list_plugins(
            show_metrics=False, show_loaders=False, show_outputs=True
        )
        out = buf.getvalue()
        assert "json" in out
        assert "stdout" in out
        assert "slack" in out
        # Scoped to the rendered rows, not the whole capture. The outputs
        # section attributes each row "built-in" or "plugin"/"plugin: <group>",
        # and this asserts none of these built-ins is credited to a plugin.
        # `list_plugins` also prints a footer naming the two entry-point groups
        # it does not render, so a bare substring check over the whole output
        # matched that sentence instead of a table row.
        rows = [line for line in out.splitlines() if "│" in line]
        assert rows, out
        assert not any("plugin" in line for line in rows), rows

    def test_metrics_are_listed(self, monkeypatch):
        """Registers its own metric rather than calling discovery.

        `discover_and_load_all_metrics()` cannot repopulate a registry another
        test cleared - it skips modules already in `sys.modules` and reports
        success having registered nothing (IC-38). Depending on it made this
        test pass or fail on the order of the fixtures above.
        """
        saved = registry._REGISTRY.copy()
        try:

            @registry.register(description="a listed metric")
            def listed_probe_metric(df):
                return MetricResult(value=1)

            buf = io.StringIO()
            monkeypatch.setattr(
                plugins_mod,
                "Console",
                lambda *a, **k: Console(file=buf, width=250, no_color=True),
            )
            plugins_mod.list_plugins(
                show_metrics=True, show_loaders=False, show_outputs=False
            )
            assert "listed_probe_metric" in buf.getvalue()
        finally:
            registry._REGISTRY.clear()
            registry._REGISTRY.update(saved)


def test_entrypoint_inventory_includes_every_documented_extension_group(monkeypatch):
    observed = []
    monkeypatch.setattr(
        plugins_mod,
        "_get_entry_points",
        lambda group: observed.append(group) or [],
    )

    plugins_mod.list_entry_points()

    assert observed == list(plugins_mod.PLUGIN_ENTRY_POINT_GROUPS)
    assert set(observed) == {
        "heldtospec.metrics",
        "heldtospec.loaders",
        "heldtospec.outputs",
        "heldtospec.ingest",
        "heldtospec.scopes",
        "heldtospec.hooks",
    }
