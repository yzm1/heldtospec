"""Six metrics answer "does this foreign key point at something", differently.

They disagree on direction, unit and denominator, and nothing in the code said
so. On one dataset - 10 child rows, 5 of them orphaned across 2 distinct
orphan values, against a parent of 5 keys of which 4 are referenced::

    referential_integrity              0.5    valid ratio of ROWS (0-1)     min:
    orphan_count                       5      orphan ROWS                   max:
    orphan_rows                        5      orphan ROWS (plus a sample)   max:
    referential_integrity_percentage   50.0   orphan % of ROWS (0-100)      max:
    referential_integrity_legacy       2      orphan DISTINCT FK VALUES     max:
    lookup_coverage                    0.8    ratio of PARENT keys used     min:

`details['orphan_percentage']` compounded it: 50.0 for the row-based metrics
and 33.33 for `referential_integrity_legacy`, which divides by distinct FK
values - the same key name, in the same file, over a different denominator.

Two registered descriptions also said "percentage" for a value that is a
ratio, and the description is what `heldtospec plugins list` prints: someone
writing `max: 5` on `foreign_key_null_rate` meaning five percent was writing
five hundred percent.

No value was changed - flipping a direction under a shipped threshold is the
failure this audit keeps finding. The contracts are documented, the
denominator is named in `details['orphan_basis']`, and these tests pin every
number so a future change cannot move one silently.
"""

import polars as pl
import pytest

CHILD = pl.DataFrame({"fk": [1, 2, 3, 4, 99, 99, 99, 99, 98, 1]})
PARENT = pl.DataFrame({"id": [1, 2, 3, 4, 5]})
PARENT_KEYS = [1, 2, 3, 4, 5]


def _call(name):
    from heldtospec.metrics.cross_table import (
        lookup_coverage,
        orphan_count,
        orphan_rows,
        referential_integrity,
        referential_integrity_legacy,
        referential_integrity_percentage,
    )

    refs = {"p": PARENT.lazy()}
    return {
        "referential_integrity": lambda: referential_integrity(
            CHILD.lazy(), "fk", refs, "p", "id"
        ),
        "orphan_count": lambda: orphan_count(CHILD.lazy(), "fk", refs, "p", "id"),
        "orphan_rows": lambda: orphan_rows(CHILD.lazy(), "fk", refs, "p", "id"),
        "referential_integrity_percentage": lambda: referential_integrity_percentage(
            CHILD.lazy(), "fk", PARENT_KEYS
        ),
        "referential_integrity_legacy": lambda: referential_integrity_legacy(
            CHILD.lazy(), "fk", PARENT_KEYS
        ),
        "lookup_coverage": lambda: lookup_coverage(CHILD.lazy(), "fk", refs, "p", "id"),
    }[name]()


CONTRACT = {
    "referential_integrity": 0.5,
    "orphan_count": 5,
    "orphan_rows": 5,
    "referential_integrity_percentage": 50.0,
    "referential_integrity_legacy": 2,
    "lookup_coverage": 0.8,
}


class TestTheContractTableHolds:
    @pytest.mark.parametrize(("metric", "expected"), sorted(CONTRACT.items()))
    def test_the_value_is_what_the_docstring_table_says(self, metric, expected):
        assert _call(metric).value == pytest.approx(expected)

    def test_the_table_covers_every_metric_in_the_module(self):
        """Guards the parametrised tests against silently losing a metric."""
        import inspect

        from heldtospec.metrics.cross_table import integrity

        registered = {
            name
            for name, obj in vars(integrity).items()
            # `__module__`, not just `isfunction`: `register` is imported into
            # this namespace and would otherwise count as a metric.
            if inspect.isfunction(obj)
            and not name.startswith("_")
            and getattr(obj, "__module__", "") == integrity.__name__
        }
        # foreign_key_null_rate takes no parent, so it is checked separately.
        assert registered - {"foreign_key_null_rate"} == set(CONTRACT)

    def test_orphan_count_and_orphan_rows_are_the_same_number(self):
        assert _call("orphan_count").value == _call("orphan_rows").value


class TestTheDenominatorIsNamed:
    """`orphan_percentage` meant two things. `orphan_basis` says which."""

    @pytest.mark.parametrize(
        "metric",
        [
            "referential_integrity",
            "orphan_count",
            "referential_integrity_percentage",
        ],
    )
    def test_the_row_based_metrics_say_rows(self, metric):
        result = _call(metric)
        assert result.details["orphan_basis"] == "rows"
        assert result.details["orphan_percentage"] == pytest.approx(50.0)

    def test_the_legacy_metric_says_distinct_values(self):
        result = _call("referential_integrity_legacy")
        assert result.details["orphan_basis"] == "distinct_fk_values"
        assert result.details["orphan_percentage"] == pytest.approx(33.33)

    def test_the_two_percentages_genuinely_differ(self):
        """Stated as the contradiction it explains."""
        assert (
            _call("referential_integrity_legacy").details["orphan_percentage"]
            != _call("orphan_count").details["orphan_percentage"]
        )


class TestEachDirectionIsPinned:
    """Degrade the data and check each value moves the documented way."""

    def _worse(self, name):
        from heldtospec.metrics.cross_table import (
            orphan_count,
            referential_integrity,
            referential_integrity_legacy,
            referential_integrity_percentage,
        )

        worse = pl.DataFrame({"fk": [1, 97, 96, 95, 99, 99, 99, 99, 98, 1]})
        refs = {"p": PARENT.lazy()}
        return {
            "referential_integrity": lambda: referential_integrity(
                worse.lazy(), "fk", refs, "p", "id"
            ),
            "orphan_count": lambda: orphan_count(worse.lazy(), "fk", refs, "p", "id"),
            "referential_integrity_percentage": lambda: (
                referential_integrity_percentage(worse.lazy(), "fk", PARENT_KEYS)
            ),
            "referential_integrity_legacy": lambda: referential_integrity_legacy(
                worse.lazy(), "fk", PARENT_KEYS
            ),
        }[name]()

    def test_referential_integrity_falls_when_integrity_falls(self):
        """Higher is better, so the rule is `min:`."""
        assert (
            self._worse("referential_integrity").value
            < CONTRACT["referential_integrity"]
        )

    @pytest.mark.parametrize(
        "metric",
        [
            "orphan_count",
            "referential_integrity_percentage",
            "referential_integrity_legacy",
        ],
    )
    def test_the_orphan_metrics_rise_when_integrity_falls(self, metric):
        """Lower is better, so the rule is `max:`."""
        assert self._worse(metric).value > CONTRACT[metric]

    def test_perfect_data_sits_at_the_good_end_of_each_scale(self):
        from heldtospec.metrics.cross_table import (
            orphan_count,
            referential_integrity,
            referential_integrity_legacy,
            referential_integrity_percentage,
        )

        clean = pl.DataFrame({"fk": [1, 2, 3]}).lazy()
        refs = {"p": PARENT.lazy()}
        assert referential_integrity(clean, "fk", refs, "p", "id").value == 1.0
        assert orphan_count(clean, "fk", refs, "p", "id").value == 0
        assert referential_integrity_percentage(clean, "fk", PARENT_KEYS).value == 0.0
        assert referential_integrity_legacy(clean, "fk", PARENT_KEYS).value == 0


class TestADescriptionDoesNotCallARatioAPercentage:
    """`heldtospec plugins list` prints the registered description, and two of them
    said "percentage" for a value between 0 and 1."""

    RATIO_VALUED = ["referential_integrity", "lookup_coverage", "foreign_key_null_rate"]
    PERCENT_VALUED = ["referential_integrity_percentage"]

    @pytest.mark.parametrize("metric", RATIO_VALUED)
    def test_a_ratio_valued_metric_says_ratio(self, metric):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        description = get_metric_metadata(metric).description.lower()
        assert "percentage" not in description, description
        assert "ratio" in description

    @pytest.mark.parametrize("metric", PERCENT_VALUED)
    def test_a_percentage_valued_metric_says_percentage(self, metric):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        assert "percentage" in get_metric_metadata(metric).description.lower()

    def test_the_ratio_valued_metrics_really_do_return_ratios(self):
        """The half of the claim that is about the code, not the prose."""
        from heldtospec.metrics.cross_table import foreign_key_null_rate

        assert 0.0 <= _call("referential_integrity").value <= 1.0
        assert 0.0 <= _call("lookup_coverage").value <= 1.0
        nulls = pl.DataFrame({"fk": [1, None, None, 4, 5, 6, 7, 8, 9, 10]}).lazy()
        result = foreign_key_null_rate(nulls, "fk")
        assert result.value == pytest.approx(0.2)
        assert result.details["null_percentage"] == pytest.approx(20.0)

    def test_the_percentage_valued_metric_really_does_return_a_percentage(self):
        assert _call("referential_integrity_percentage").value == pytest.approx(50.0)


class TestPolarsCountIsNotUsed:
    def test_no_deprecation_warning_from_any_of_them(self):
        """`pl.count()` has warned on every call since Polars 0.20.5; this
        module had seven."""
        import warnings

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for metric in CONTRACT:
                _call(metric)
        deprecations = [
            str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)
        ]
        assert not deprecations, deprecations
