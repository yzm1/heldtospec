"""A metric must not report a passing score for a column it could not read.

`research_source_hallucination_proxy` scored **100.0** on a numeric column. Its
own details said so: `checked_count: 0`. Three values went into the loop, every
one was skipped by `isinstance(cit, str)`, and the percentage fell through to
`100.0 if checked_count == 0`. Higher is better for this metric and it is gated
with `min:`, so a column containing no sources at all passed a
"sources look plausible" gate perfectly.

The metric *does* document returning 100.0 for an empty column, vacuously, and
that case is left alone - there is a real difference between "no data" and "data
this metric cannot read". The second is inapplicability, and every sibling string
metric already handles it the same way: `email_format`, `url_format`,
`uuid_format`, `phone_format` and `json_parseable` all return `None` on a numeric
column, which skips the threshold with a warning instead of satisfying it.

Found by the asymmetry technique (findings 463, 464, 466): six metrics that
should behave alike given one input, and the one that answered differently was
the finding.

The second test is the general form. It is the same principle as finding 435 -
a metric that cannot produce a number must say so rather than hand back one that
looks real - expressed as something checkable across the whole registry.
"""

import polars as pl
import pytest

from quivra.capabilities import MetricInputMode
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.registry import _REGISTRY

discover_and_load_all_metrics()

NUMERIC = pl.LazyFrame({"c": [1.0, 2.0, 3.0]}, schema={"c": pl.Float64})
STRINGS = pl.LazyFrame({"c": ["x", "y", "z"]}, schema={"c": pl.Utf8})

#: Keys a metric uses to say how much it actually examined.
COUNT_KEYS = ("checked_count", "count", "evaluated_count", "n_checked")

METRIC = "research_source_hallucination_proxy"

#: String-format metrics, which must all decline a numeric column alike.
STRING_FORMAT_SIBLINGS = [
    "email_format",
    "json_parseable",
    "phone_format",
    "url_format",
    "uuid_format",
]


def _run(name, frame):
    return _REGISTRY[name].callable(frame)


def test_an_unreadable_column_is_declined_not_scored():
    result = _run(METRIC, NUMERIC)
    assert result.value is None, (
        f"a numeric column scored {result.value!r} on a citation-plausibility "
        "metric gated with min:"
    )
    assert result.error


def test_a_genuinely_empty_column_keeps_its_documented_answer():
    """The docstring promises 100.0 vacuously for an empty column. Changing that
    would be a different decision, and it is not this one."""
    empty = pl.LazyFrame({"c": []}, schema={"c": pl.Utf8})
    assert _run(METRIC, empty).value == 100.0


def test_real_citations_still_score():
    good = pl.LazyFrame(
        {"c": ["Journal of Testing, Vol 4, 2021"]}, schema={"c": pl.Utf8}
    )
    assert _run(METRIC, good).value == 100.0


def test_implausible_citations_still_fail():
    """Over-correction guard: text the metric *can* read must still be judged."""
    assert _run(METRIC, STRINGS).value == 0.0


@pytest.mark.parametrize("name", STRING_FORMAT_SIBLINGS)
def test_the_siblings_agree(name):
    """The comparison that located the defect, kept so the group cannot drift
    apart again."""
    result = _run(name, NUMERIC)
    assert result.value is None, f"{name} scored {result.value!r} on a numeric column"


def _runnable_column_metrics():
    return sorted(
        name
        for name, meta in _REGISTRY.items()
        if meta.input_mode is MetricInputMode.COLUMN
        and not any(
            spec.get("required") for spec in (meta.parameters or {}).values()
        )
    )


def test_the_sweep_has_metrics_to_check():
    assert len(_runnable_column_metrics()) >= 25, _runnable_column_metrics()


@pytest.mark.parametrize("name", _runnable_column_metrics())
@pytest.mark.parametrize("label", ["numeric", "strings"])
def test_no_metric_reports_a_value_having_checked_nothing(name, label):
    """Derived, not listed: every runnable column metric, against a dtype it may
    or may not handle. A metric whose own details say it examined zero items has
    measured nothing, and a number it returns anyway is indistinguishable from a
    real measurement to every threshold in the system."""
    frame = NUMERIC if label == "numeric" else STRINGS
    try:
        result = _run(name, frame)
    except Exception:
        # Raising is a different contract and not what this test judges.
        return

    if result.value is None or result.error:
        return

    details = result.details or {}
    for key in COUNT_KEYS:
        if key in details and details[key] == 0:
            pytest.fail(
                f"{name} on a {label} column reported {result.value!r} while its "
                f"own details say {key}=0"
            )
