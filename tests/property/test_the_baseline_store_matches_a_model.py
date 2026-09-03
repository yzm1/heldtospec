"""Random sequences of store operations, checked against a model after each one.

The generation axis of this suite reaches only single calls: every property
here builds a frame, calls a metric once and asserts something about the
answer. Nothing generates a *sequence*, and `BaselineStore` is the piece where
that matters -- it persists to disk, is keyed on a composite identity, and is
driven by `watch learn` and `watch run` in whatever order an operator runs
them.

Bugs in stateful code live in orderings, not in single calls: saving twice for
one identity, listing after a save that should have overwritten, two identities
that differ only in `column` colliding on one key, a dataset filter that leaks
rows from another dataset. An example test covers the sequence its author
thought of.

The model is a plain dict keyed the way the store's own identity says it should
be. After every operation the real store is compared against it in full, so a
divergence is caught at the step that caused it rather than at some later read.

`stateful_step_count` is left at the Hypothesis default: this drives real file
IO, and the defects being hunted show up in short sequences.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity

#: Deliberately tiny, so collisions and overwrites are common rather than rare.
DATASETS = st.sampled_from(["orders", "users"])
CHECKS = st.sampled_from(["freshness", "volume"])
METRICS = st.sampled_from(["row_count", "column_null_percentage"])
COLUMNS = st.sampled_from([None, "email", "amount"])


def _key(identity: MetricIdentity) -> tuple[str, str, str, str | None]:
    return (
        identity.dataset,
        identity.check_name,
        identity.metric_name,
        identity.column,
    )


class BaselineStoreModel(RuleBasedStateMachine):
    """A dict that behaves the way the store is documented to."""

    def __init__(self) -> None:
        # Built per example rather than by a fixture: a function-scoped fixture
        # patching class state fights Hypothesis's own per-example setup, which
        # it reports as `FlakyStrategyDefinition`. `mkdtemp` is left for the
        # runner to clean; the store writes real files, which is the point.
        super().__init__()
        self.store = BaselineStore(tempfile.mkdtemp(prefix="baseline-model-"))
        self.model: dict[tuple[str, str, str, str | None], float] = {}

    @rule(
        dataset=DATASETS,
        check=CHECKS,
        metric=METRICS,
        column=COLUMNS,
        mean=st.floats(min_value=-1e6, max_value=1e6, allow_nan=False),
        count=st.integers(min_value=1, max_value=500),
    )
    def save(
        self,
        dataset: str,
        check: str,
        metric: str,
        column: str | None,
        mean: float,
        count: int,
    ) -> None:
        identity = MetricIdentity(
            dataset=dataset, check_name=check, metric_name=metric, column=column
        )
        self.store.save(
            Baseline(
                identity=identity,
                stats=BaselineStats(
                    sample_count=count,
                    mean=mean,
                    last_updated=datetime.now(timezone.utc),
                ),
                recent_values=[mean],
            )
        )
        self.model[_key(identity)] = mean

    @rule(dataset=DATASETS, check=CHECKS, metric=METRICS, column=COLUMNS)
    def load(self, dataset: str, check: str, metric: str, column: str | None) -> None:
        identity = MetricIdentity(
            dataset=dataset, check_name=check, metric_name=metric, column=column
        )
        loaded = self.store.load(identity)
        expected = self.model.get(_key(identity))

        if expected is None:
            assert loaded is None, (
                f"the store returned a baseline for {_key(identity)}, which was "
                "never saved"
            )
        else:
            assert loaded is not None, f"{_key(identity)} was saved and did not load"
            assert loaded.stats.mean == expected, (
                f"{_key(identity)} loaded mean {loaded.stats.mean} after "
                f"{expected} was saved"
            )

    @invariant()
    def listing_matches_the_model(self) -> None:
        listed = {_key(b.identity) for b in self.store.list_baselines()}

        assert listed == set(self.model), {
            "in the store and not the model": sorted(
                map(str, listed - set(self.model))
            ),
            "saved and not listed": sorted(map(str, set(self.model) - listed)),
        }

    @invariant()
    def a_dataset_filter_returns_only_that_dataset(self) -> None:
        for dataset in ("orders", "users"):
            listed = self.store.list_baselines(dataset)
            assert all(b.identity.dataset == dataset for b in listed), (
                f"list_baselines({dataset!r}) returned "
                f"{sorted({b.identity.dataset for b in listed})}"
            )
            expected = {key for key in self.model if key[0] == dataset}
            assert {_key(b.identity) for b in listed} == expected


TestBaselineStoreMatchesAModel = BaselineStoreModel.TestCase
TestBaselineStoreMatchesAModel.settings = settings(max_examples=40, deadline=None)
