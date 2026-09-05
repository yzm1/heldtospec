"""What happens to a baseline file that cannot be parsed.

`BaselineStore.save` reads the existing file, merges the new baseline in, and
writes it back. The comment on that branch records what it is for: an earlier
version started from `{}` when the read failed and then wrote, so **a single
truncated write destroyed every baseline for the dataset with no warning** --
and the next anomaly check silently had nothing to compare against, which is
the same green-run-over-nothing shape the remote guard exists to prevent.

The recovery it grew has two branches and neither had a test:

  * the damaged file is renamed to `.json.corrupt` and the save continues, so
    the operator keeps the bytes and the run keeps working; and
  * if that rename fails, the save **refuses** and raises rather than
    overwriting a file it could not back up.

The second is the one worth having a test for. It is the branch that runs when
the filesystem is already misbehaving, it destroys data if it is wrong, and it
is the least likely to be exercised by accident.

These are unit tests against the store rather than a state machine over
sequences. The sequences are covered by
`tests/property/test_the_baseline_store_matches_a_model.py`; what that model
cannot express is a file damaged behind the store's back, which is exactly
when this code runs.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import pytest

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity

DATASET = "orders"
DAMAGED = '{"orders|nightly|column_mean|amount": {"stats": {"mean": 1'


def identity(metric: str = "column_mean") -> MetricIdentity:
    return MetricIdentity(
        dataset=DATASET, check_name="nightly", metric_name=metric, column="amount"
    )


def baseline(mean: float, metric: str = "column_mean") -> Baseline:
    return Baseline(
        identity=identity(metric),
        stats=BaselineStats(
            sample_count=3, mean=mean, last_updated=datetime.now(timezone.utc)
        ),
        recent_values=[mean],
    )


@pytest.fixture
def store(tmp_path):
    return BaselineStore(str(tmp_path))


def _file_for(store: BaselineStore):
    return store._get_file_path(DATASET)


class TestADamagedFileIsKeptNotDiscarded:
    def test_the_bytes_are_preserved_beside_the_new_file(self, store, caplog):
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            store.save(baseline(10.0))

        preserved = path.with_suffix(".json.corrupt")
        assert preserved.exists(), "the damaged file was discarded"
        assert preserved.read_text() == DAMAGED, (
            "the preserved copy is not the bytes that were there; recovery "
            "means the operator gets what they had"
        )

    def test_the_save_still_succeeds(self, store):
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        store.save(baseline(10.0))

        loaded = store.load(identity())
        assert loaded is not None
        assert loaded.stats.mean == 10.0

    def test_the_error_names_both_files_and_says_what_was_lost(self, store, caplog):
        """An operator reading the log has to know where the bytes went."""
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        with caplog.at_level(logging.ERROR, logger="heldtospec"):
            store.save(baseline(10.0))

        message = caplog.text
        assert str(path) in message
        assert ".json.corrupt" in message
        assert "not in the new file" in message, message

    def test_the_new_file_really_does_start_over(self, store):
        """The log says previously stored baselines are gone. That has to be
        true, or the message is the misleading part."""
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        store.save(baseline(10.0))

        assert set(json.loads(path.read_text())) == {identity().to_key()}


class TestAFileItCannotBackUpIsNotOverwritten:
    """The branch that runs when the filesystem is already misbehaving."""

    def test_it_raises_rather_than_writing(self, store, monkeypatch, caplog):
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        def refuse(self, target):
            raise OSError("read-only file system")

        monkeypatch.setattr("pathlib.Path.replace", refuse)

        with (
            caplog.at_level(logging.ERROR, logger="heldtospec"),
            pytest.raises(OSError, match="read-only"),
        ):
            store.save(baseline(10.0))

        assert "refusing to overwrite" in caplog.text, caplog.text

    def test_the_damaged_bytes_are_still_there(self, store, monkeypatch):
        """The whole point: a failed backup must not cost the operator the
        data the backup was protecting."""
        path = _file_for(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAMAGED)

        monkeypatch.setattr(
            "pathlib.Path.replace",
            lambda self, target: (_ for _ in ()).throw(OSError("nope")),
        )

        with pytest.raises(OSError):
            store.save(baseline(10.0))

        assert path.read_text() == DAMAGED


class TestAReadableFileIsMergedNotReplaced:
    """The control. Without it "the file starts over" could be true always."""

    def test_an_existing_baseline_survives_a_second_save(self, store):
        store.save(baseline(10.0, metric="column_mean"))
        store.save(baseline(20.0, metric="column_sum"))

        assert store.load(identity("column_mean")).stats.mean == 10.0
        assert store.load(identity("column_sum")).stats.mean == 20.0

    def test_no_corrupt_file_is_left_behind(self, store):
        store.save(baseline(10.0))

        assert not _file_for(store).with_suffix(".json.corrupt").exists()
