"""A value Prometheus cannot record must be absent, not zero.

`PrometheusOutput` sets a gauge per metric row:

    if val is not None and isinstance(val, (int, float)):
        metric_value.labels(**labels).set(val)

That conjunction looks redundant next to the bare `except` below it -- a
non-numeric value would raise inside `.set()` and be swallowed either way. It
is not redundant, and the reason is a property of `prometheus_client` rather
than of this code: **`.labels(...)` registers the label combination and
creates the child gauge at `0.0` before `.set()` is ever called.** A failed
`set` therefore leaves a series behind, exported as zero.

    Gauge("probe", "d", ["a"]).labels(a="x").set("not a number")
      -> ValueError, and the export still contains  probe{a="x"} 0.0

Zero is not a neutral reading for these metrics. `column_null_percentage` of 0
is perfect, `outlier_count` of 0 is clean, `duplicate_row_count` of 0 is
ideal. An alerting rule that fires on a *high* value sees nothing wrong, and a
dashboard shows a flat green line, for a metric that produced no number at
all. This is the same family as the NaN findings in `metrics/stats.py` and
`metrics/stability_checks.py`: **unmeasurable arriving as fine**, now in a
third place and with a monitoring system reading it.

The existing tests mock `Gauge` wholesale, so they cannot see any of this --
what they observe is that a method was called, not what a scrape would return.
These use a real `CollectorRegistry` and read `generate_latest`, which is the
only thing that answers the question the metric exists to answer.
"""

from __future__ import annotations

from unittest.mock import patch

import polars as pl
import pytest

prometheus_client = pytest.importorskip("prometheus_client")

from prometheus_client import generate_latest  # noqa: E402

from heldtospec.output.prometheus import PrometheusOutput  # noqa: E402


class _Result:
    def __init__(self, data: dict) -> None:
        self.results = pl.DataFrame(data)


def _exported(data: dict, **config) -> str:
    """Everything a scrape would return for this result.

    Only the writer is patched: the registry, the gauges and the exposition
    format are the real ones, because the claim under test is about what
    Prometheus receives.
    """
    captured: dict = {}

    def capture(path, registry):  # noqa: ARG001
        captured["registry"] = registry

    with patch("heldtospec.output.prometheus.write_to_textfile", capture):
        PrometheusOutput().write(_Result(data), {"file_path": "/dev/null", **config})

    return generate_latest(captured["registry"]).decode()


BASE = {"metric": ["column_null_percentage"], "column": ["email"]}


class TestAValueThatIsNotANumber:
    @pytest.mark.parametrize(
        ("label", "value"),
        [("text", "n/a"), ("none", None)],
    )
    def test_no_series_is_exported_for_it(self, label: str, value):
        exported = _exported({**BASE, "value": [value]})

        assert "heldtospec_check_value{" not in exported, (
            f"a {label} value produced a series, which a scrape reads as a number"
        )

    @pytest.mark.parametrize(("label", "value"), [("text", "n/a"), ("none", None)])
    def test_and_certainly_not_as_zero(self, label: str, value):
        """The specific reading that matters: zero is the *good* value for
        most of these metrics, so an unmeasurable one exported as zero is
        indistinguishable from a perfect result."""
        exported = _exported({**BASE, "value": [value]})

        assert (
            "column_null_percentage"
            not in exported.replace("# HELP", "").replace("# TYPE", "")
            or "0.0" not in exported
        )

    def test_a_numeric_value_is_exported(self):
        """Non-vacuity: the writer must still export the ordinary case, or
        every assertion above passes against a plugin that exports nothing."""
        exported = _exported({**BASE, "value": [2.5]})

        assert "heldtospec_check_value{" in exported
        assert "2.5" in exported

    def test_an_integer_value_is_exported(self):
        exported = _exported({"metric": ["row_count"], "column": [None], "value": [42]})

        assert "42" in exported

    def test_a_mixed_frame_exports_only_what_it_could_read(self):
        """The shape a real run produces: some metrics answer, some decline.

        The readable one must survive the unreadable one -- a single
        non-numeric row must neither suppress the export nor join it.
        """
        frame = pl.DataFrame(
            {
                "metric": ["row_count", "schema_drift"],
                "column": [None, None],
                "value": pl.Series("value", [100, "not applicable"], dtype=pl.Object),
            }
        )
        captured: dict = {}

        def capture(path, registry):  # noqa: ARG001
            captured["registry"] = registry

        result = _Result({**BASE, "value": [1.0]})
        result.results = frame
        with patch("heldtospec.output.prometheus.write_to_textfile", capture):
            PrometheusOutput().write(result, {"file_path": "/dev/null"})
        exported = generate_latest(captured["registry"]).decode()

        values = [
            line
            for line in exported.splitlines()
            if line.startswith("heldtospec_check_value{")
        ]

        assert len(values) == 1, values
        assert 'metric="row_count"' in values[0]
        assert "100" in values[0]


class TestWhyTheGuardIsNotRedundant:
    """The property of `prometheus_client` the guard exists for.

    Asserted directly, because it is the whole reason the conjunction cannot
    be loosened, and it is a fact about a dependency rather than about this
    code -- the kind that changes under you without any local edit.
    """

    def test_labels_creates_a_series_before_set_is_called(self):
        registry = prometheus_client.CollectorRegistry()
        gauge = prometheus_client.Gauge("probe", "d", ["a"], registry=registry)

        with pytest.raises(ValueError):
            gauge.labels(a="x").set("not a number")

        assert 'probe{a="x"} 0.0' in generate_latest(registry).decode(), (
            "if this ever stops being true the guard is merely defensive; "
            "while it is true the guard is what keeps an unmeasured metric "
            "out of the export"
        )


class TestBothSpellingsOfThePath:
    """`file_path` and `path` are both accepted, and only a real conflict is
    worth a warning."""

    def _warnings(self, caplog, **config) -> str:
        import logging

        captured: dict = {}

        def capture(path, registry):  # noqa: ARG001
            captured["registry"] = registry

        with (
            caplog.at_level(logging.WARNING),
            patch("heldtospec.output.prometheus.write_to_textfile", capture),
        ):
            PrometheusOutput().write(_Result({**BASE, "value": [1.0]}), config)
        return caplog.text

    def test_two_different_paths_are_reported(self, caplog):
        text = self._warnings(caplog, file_path="/a/x.prom", path="/b/y.prom")

        assert "/a/x.prom" in text and "/b/y.prom" in text
        assert "using 'file_path'" in text

    def test_the_same_path_written_twice_is_not_a_conflict(self, caplog):
        """There is nothing ambiguous to warn about, and a warning here trains
        the reader to ignore the one that matters."""
        text = self._warnings(caplog, file_path="/a/x.prom", path="/a/x.prom")

        assert "using 'file_path'" not in text

    def test_either_alone_is_silent(self, caplog):
        assert "using 'file_path'" not in self._warnings(caplog, path="/a/x.prom")
        assert "using 'file_path'" not in self._warnings(caplog, file_path="/a/x.prom")
