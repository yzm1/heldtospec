"""Sequences of stored runs, against a model of what a baseline should return.

`ResultStore.get_baseline_metric` is what `--compare-to-baseline` and anomaly
detection read. Its contract is four rules at once, and each interacts with the
others:

  * most recent first, ordered by the run's timestamp;
  * at most `limit` values;
  * runs recorded as sampled are excluded, because one `--sample` run joining
    a series of full ones inflates the deviation far enough that a genuine
    drop stops registering -- the defect its comment records; and
  * `column_name=None` means *the metric with no column*, not "any column".

Example tests fix one interleaving each. What they cannot cover is the
interaction: whether the limit is applied before or after the sampled runs are
excluded, whether a sampled run that is the most recent hides a full one,
whether a metric stored with a column and without one share a series. Those
are properties of a sequence, so the sequence is generated.

The model is a plain list of (timestamp, value) per key, filtered and sorted
the way the docstring says -- not the way the SQL says, which would only
restate the query. It is written from the contract, so if the query and the
contract disagree the model sides with the contract.

Timestamps are drawn as distinct integers and converted, rather than generated
freely: ties in `ORDER BY timestamp` are resolved by SQLite however it likes,
and asserting an order the contract does not promise would make this flaky
rather than correct. `test_a_tie_is_not_claimed_to_be_ordered` records that
boundary explicitly.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from heldtospec.history.models import HistoricalMetricResult, HistoricalRun
from heldtospec.history.store import ResultStore

SOURCES = st.sampled_from(["orders", "customers"])
METRICS = st.sampled_from(["row_count", "column_mean"])
COLUMNS = st.sampled_from([None, "amount", "id"])
EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


class HistoryStoreMatchesAModel(RuleBasedStateMachine):
    """Save runs; the model says what every baseline query must return."""

    def __init__(self) -> None:
        # Built per example rather than by a fixture, for the reason
        # `test_the_baseline_store_matches_a_model.py` records: a
        # function-scoped fixture fights Hypothesis's per-example setup and it
        # reports `FlakyStrategyDefinition`.
        super().__init__()
        directory = tempfile.mkdtemp(prefix="history-model-")
        self.store = ResultStore(f"{directory}/history.db")
        self.model: dict[tuple[str, str, str | None], list[tuple[int, float]]] = {}
        self.tick = 0

    @rule(
        source=SOURCES,
        metric=METRICS,
        column=COLUMNS,
        value=st.floats(min_value=-1e6, max_value=1e6, allow_nan=False),
        sampled=st.booleans(),
    )
    def save(
        self, source: str, metric: str, column: str | None, value: float, sampled: bool
    ) -> None:
        self.tick += 1
        run_id = f"run-{self.tick}"
        self.store.save_run(
            HistoricalRun(
                run_id=run_id,
                timestamp=EPOCH + timedelta(minutes=self.tick),
                status="success",
                metadata={"sampling": {"rows": 10}} if sampled else {},
            ),
            [
                HistoricalMetricResult(
                    run_id=run_id,
                    source_name=source,
                    metric_name=metric,
                    column_name=column,
                    metric_value=value,
                )
            ],
        )
        if not sampled:
            self.model.setdefault((source, metric, column), []).append(
                (self.tick, value)
            )

    @invariant()
    def every_series_matches(self) -> None:
        for (source, metric, column), stored in self.model.items():
            expected = [value for _, value in sorted(stored, reverse=True)][:5]
            actual = self.store.get_baseline_metric(source, metric, column)
            assert actual == expected, (
                f"{source}/{metric}/{column}: store returned {actual}, "
                f"the contract says {expected}"
            )

    @invariant()
    def a_key_never_written_is_empty(self) -> None:
        """A series with no *unsampled* run must be empty, not merely short."""
        for source in ("orders", "customers"):
            for metric in ("row_count", "column_mean"):
                for column in (None, "amount", "id"):
                    if (source, metric, column) in self.model:
                        continue
                    assert (
                        self.store.get_baseline_metric(source, metric, column) == []
                    ), f"{source}/{metric}/{column} answered without an unsampled run"


HistoryStoreMatchesAModel.TestCase.settings = settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
    stateful_step_count=12,
)
TestHistoryStoreMatchesAModel = HistoryStoreMatchesAModel.TestCase


def test_a_tie_is_not_claimed_to_be_ordered(tmp_path):
    """Two runs at the same instant have no promised order between them.

    The model above draws distinct timestamps for this reason: `ORDER BY
    r.timestamp DESC` leaves ties to SQLite, and asserting a particular order
    for them would make the sequence test flaky rather than correct. What the
    contract does promise, and what is asserted here, is that neither value is
    lost and that the tie does not displace a genuinely newer run.
    """
    store = ResultStore(str(tmp_path / "history.db"))
    same_instant = EPOCH + timedelta(minutes=5)

    for run_id, when, value in (
        ("tie-a", same_instant, 1.0),
        ("tie-b", same_instant, 2.0),
        ("newer", same_instant + timedelta(minutes=1), 3.0),
    ):
        store.save_run(
            HistoricalRun(run_id=run_id, timestamp=when, status="success"),
            [
                HistoricalMetricResult(
                    run_id=run_id,
                    source_name="orders",
                    metric_name="row_count",
                    column_name=None,
                    metric_value=value,
                )
            ],
        )

    values = store.get_baseline_metric("orders", "row_count", None)

    assert values[0] == 3.0, f"the newer run must lead, got {values}"
    assert sorted(values) == [1.0, 2.0, 3.0], f"a tied run was dropped: {values}"
