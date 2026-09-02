"""`@register("my_metric")` must say what is wrong with it.

`register` takes no metric name: the name comes from the function or class
name, or from a `name` attribute. But `@register("my_metric")` is the idiom
Flask, click and pytest use, so it is the first thing many readers will try.

The string was taken as the metric object, and the failure surfaced as

    Metric object for 'my_metric' must be callable (e.g., implement __call__).

which names the string as though it were the user's function, and sends them
to inspect code that is perfectly fine. The mistake is in the decorator call,
one line above.
"""

from __future__ import annotations

import pytest

from heldtospec import MetricResult, register
from heldtospec.errors import ConfigError


def test_a_positional_name_is_diagnosed_as_such():
    with pytest.raises(ConfigError) as caught:
        register("my_metric")

    message = str(caught.value)
    assert "does not take a metric name" in message, message
    assert "must be callable" not in message, (
        "the old message blamed the user's function:\n" + message
    )


def test_the_message_shows_both_ways_to_supply_the_name():
    with pytest.raises(ConfigError) as caught:
        register("my_metric")

    message = str(caught.value)
    assert "@register" in message
    assert '`name = "my_metric"`' in message or 'name = "my_metric"' in message
    assert "my_metric" in message


def test_the_advice_in_the_message_actually_works():
    """Both forms it recommends are registered here, so the advice cannot rot
    into something that no longer applies."""

    @register
    def a_named_function(lf):
        return MetricResult(value=1.0)

    @register
    class AClassWithAName:
        name = "a_class_with_a_name"

        def __call__(self, lf):
            return MetricResult(value=2.0)

    from heldtospec.registry import get_all_metrics

    registered = get_all_metrics()
    assert "a_named_function" in registered, sorted(registered)[:5]
    assert "a_class_with_a_name" in registered, sorted(registered)[:5]


def test_keyword_arguments_are_still_accepted():
    """The message claims they are; that claim is checked."""

    @register(description="documented via a keyword")
    def a_metric_with_a_description(lf):
        return MetricResult(value=3.0)

    from heldtospec.registry import get_all_metrics

    assert "a_metric_with_a_description" in get_all_metrics()


def test_a_non_string_non_callable_still_reports_the_old_way():
    """The new branch is for strings only. An int is not a plausible name
    mistake, and the callable check is the right diagnosis for it."""
    with pytest.raises(ConfigError) as caught:
        register(42)

    assert "must be callable" in str(caught.value)
