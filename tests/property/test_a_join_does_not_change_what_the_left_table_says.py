"""Joining must not change the answers the left table already gave.

The metamorphic relation for `dag.py`, and the one the testing strategy names
for it: a join against a unique key must not change the row count. The reason
it matters is not the count itself. A join whose right key repeats emits one
row per match, so a three-order table joined to a customer table with a
duplicate customer becomes four rows -- and every metric computed afterwards
is computed over the inflated frame. `column_sum` of `amount` reports 700
where the orders total 600. Nothing failed, nothing was null, and the run is
green.

That is the worst failure shape this project has: a number that is wrong and
confident. It is also the classic data-pipeline defect -- a fan-out join is
how a duplicated dimension row silently inflates a fact table -- and it is
worth stating as a property rather than as an example, because it holds for
every metric at once: if the row multiset changes, every question about the
left table has a different answer.

The tests below assert both halves. A unique right key preserves the row
count *and* every metric over the left columns. A repeated right key
multiplies them, which is Polars' documented join semantics and correct as
SQL -- and this file records that HeldToSpec today does it with no signal of
any kind, not a warning, not a field in the result. `test_nothing_reports_the
_multiplication` is the one to delete when that changes; it fails loudly, by
design, the moment a signal is added.
"""

from __future__ import annotations

import logging

import polars as pl
import pytest

from heldtospec.config.models import DataSourceDefinition, FileSource, JoinRule
from heldtospec.dag import build_dataset

ORDERS = "order_id,cust_id,amount\n1,10,100\n2,20,200\n3,30,300\n"
UNIQUE_CUSTOMERS = "cust_id,region\n10,emea\n20,amer\n30,emea\n"
#: Customer 10 twice -- one duplicated dimension row, the whole defect.
REPEATED_CUSTOMERS = "cust_id,region\n10,emea\n10,apac\n20,amer\n30,emea\n"


def joined(tmp_path, customers: str, how: str = "left") -> pl.DataFrame:
    (tmp_path / "orders.csv").write_text(ORDERS)
    (tmp_path / "customers.csv").write_text(customers)
    definition = DataSourceDefinition(
        name="orders_with_region",
        files=[
            FileSource(alias="o", path=str(tmp_path / "orders.csv")),
            FileSource(alias="c", path=str(tmp_path / "customers.csv")),
        ],
        join=[JoinRule(left="o.cust_id", right="c.cust_id", how=how)],
    )
    return build_dataset(definition, {}).collect()


def measure(frame: pl.DataFrame, metric: str, column: str = "amount"):
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import _REGISTRY

    discover_and_load_all_metrics()
    return _REGISTRY[metric].callable(frame.lazy().select(column)).value


class TestAUniqueKeyChangesNothingButTheColumns:
    """The relation itself: matching one-to-one adds columns, not rows."""

    @pytest.mark.parametrize("how", ["left", "inner"])
    def test_the_row_count_is_preserved(self, tmp_path, how):
        assert joined(tmp_path, UNIQUE_CUSTOMERS, how).height == 3

    @pytest.mark.parametrize(
        "metric", ["column_sum", "column_mean", "column_max", "column_min"]
    )
    def test_every_metric_over_a_left_column_is_unchanged(self, tmp_path, metric):
        """Stated per metric because the relation holds for all of them at
        once: an unchanged row multiset cannot change any aggregate."""
        before = measure(pl.DataFrame({"amount": [100, 200, 300]}), metric)
        after = measure(joined(tmp_path, UNIQUE_CUSTOMERS), metric)

        assert after == before, f"{metric} moved from {before} to {after}"

    def test_the_right_columns_do_arrive(self, tmp_path):
        """Otherwise "nothing changed" could be satisfied by doing nothing."""
        frame = joined(tmp_path, UNIQUE_CUSTOMERS)

        assert "region" in frame.columns
        assert frame.sort("order_id")["region"].to_list() == ["emea", "amer", "emea"]


class TestARepeatedKeyMultipliesEverything:
    """One duplicated dimension row, and every aggregate is wrong."""

    def test_the_row_count_grows(self, tmp_path):
        assert joined(tmp_path, REPEATED_CUSTOMERS).height == 4

    def test_the_order_that_matched_twice_appears_twice(self, tmp_path):
        frame = joined(tmp_path, REPEATED_CUSTOMERS)

        assert frame.filter(pl.col("order_id") == 1).height == 2

    def test_the_total_is_inflated(self, tmp_path):
        """The consequence in the tool's own terms.

        A `column_sum` threshold on `amount` is checked against 700 when the
        orders total 600. A `row_count` threshold sees 4 orders where there
        are 3. Neither metric is broken; both are answering about a frame the
        configuration did not describe.
        """
        assert measure(joined(tmp_path, REPEATED_CUSTOMERS), "column_sum") == 700
        assert measure(pl.DataFrame({"amount": [100, 200, 300]}), "column_sum") == 600

    def test_nothing_reports_the_multiplication(self, tmp_path, caplog):
        """Characterization, and the one test here that should fail one day.

        Polars can refuse this itself -- `join(..., validate="m:1")` raises
        when the right key repeats, and the default `m:m` costs nothing -- so
        the capability is a config field away. Until that decision is taken,
        this records exactly how silent the current behaviour is, so that
        adding any signal breaks a test that says why.
        """
        with caplog.at_level(logging.DEBUG, logger="heldtospec"):
            frame = joined(tmp_path, REPEATED_CUSTOMERS)

        assert frame.height == 4
        assert "successfully" in caplog.text, "the build reports success"

        noisy = [
            line
            for line in caplog.text.splitlines()
            if any(
                word in line.lower()
                for word in ("duplicat", "fan-out", "multipli", "row count", "unique")
            )
        ]
        assert not noisy, (
            "something now reports the row multiplication -- good. Replace this "
            f"test with one asserting what it says: {noisy}"
        )
