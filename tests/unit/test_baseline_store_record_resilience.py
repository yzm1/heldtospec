"""One damaged baseline record must not take the whole store with it.

`BaselineStore.list_baselines` already degrades gracefully when a *file* is
unreadable - it logs "Skipping unreadable baseline file" and continues, with a
comment saying why: "Say so rather than returning a silently short list."

A malformed *record* inside a readable file got no such treatment.
`Baseline.model_validate(value)` raised straight out of `list_baselines`, so one
bad entry returned nothing at all - for every dataset in the store, not just the
damaged one. That is worse than the short list the file-level path was written
to avoid. `load()` had the same gap, raising where the unreadable-file path
returns `None`.

The fixtures build real `Baseline` objects rather than hand-written JSON. An
earlier version of this test wrote the schema out by hand, got it wrong, and
reported zero baselines for the wrong reason - the same mistake finding 408 is
about.
"""

import json

import pytest

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity


def _identity(dataset: str = "sales") -> MetricIdentity:
    return MetricIdentity(
        dataset=dataset, check_name="c", metric_name="row_count", column=None, tags={}
    )


def _baseline(dataset: str = "sales") -> Baseline:
    return Baseline(
        identity=_identity(dataset),
        stats=BaselineStats(
            sample_count=2,
            mean=1.5,
            stddev=0.5,
            min=1.0,
            max=2.0,
            median=1.5,
            q1=1.0,
            q3=2.0,
            mad=0.5,
        ),
        recent_values=[1.0, 2.0],
    )


@pytest.fixture
def store_with_a_damaged_record(tmp_path):
    """A readable JSON file holding one good record and one malformed one."""
    store = BaselineStore(str(tmp_path / "baselines"))
    store.save(_baseline())
    path = store._get_file_path("sales")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data) == 1, "fixture expected exactly one saved record"
    data["damaged"] = {"identity": "not-an-object"}
    path.write_text(json.dumps(data), encoding="utf-8")
    return store


def test_a_damaged_record_does_not_hide_the_good_ones(store_with_a_damaged_record):
    found = store_with_a_damaged_record.list_baselines()
    assert len(found) == 1, found
    assert found[0].identity.dataset == "sales"


def test_the_damaged_record_is_reported_not_swallowed(
    store_with_a_damaged_record, caplog
):
    """Skipping quietly would make a lost baseline indistinguishable from one
    that was never written."""
    with caplog.at_level("ERROR"):
        store_with_a_damaged_record.list_baselines()
    assert "damaged" in caplog.text
    assert "unreadable baseline record" in caplog.text


def test_load_treats_an_unparseable_record_as_absent(tmp_path, caplog):
    """Consistent with the unreadable-file path, which returns None."""
    store = BaselineStore(str(tmp_path / "baselines"))
    store.save(_baseline())
    path = store._get_file_path("sales")
    data = json.loads(path.read_text(encoding="utf-8"))
    key = next(iter(data))
    data[key] = {"identity": "not-an-object"}
    path.write_text(json.dumps(data), encoding="utf-8")

    with caplog.at_level("ERROR"):
        assert store.load(_identity()) is None
    assert "treating it as absent" in caplog.text


def test_an_undamaged_store_is_unaffected(tmp_path):
    """Guard against over-fixing: the ordinary path must still return data."""
    store = BaselineStore(str(tmp_path / "baselines"))
    store.save(_baseline())
    assert len(store.list_baselines()) == 1
    assert store.load(_identity()) is not None
