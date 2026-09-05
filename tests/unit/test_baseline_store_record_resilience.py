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

Fixing those two left a third reader behind. `load()` looks up the canonical
key first and a pre-0.3.0 delimiter key second, and only the first lookup was
guarded -- so the same damaged bytes made `list_baselines()` return cleanly and
`load()` die with a raw `pydantic.ValidationError`. The branch that kept
raising is the migration path, which is where damaged records are *most*
likely: it exists to read files written by an older version. A `watch` run
against one of those aborted with a traceback naming pydantic instead of
re-learning the baseline.

All three readers now go through one `_parse_record`, so "a record we cannot
parse is a baseline we do not have" is decided once rather than three times.
The tests below cover each reader separately anyway, because a shared helper
is only shared until someone inlines it back.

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
    assert "is unreadable" in caplog.text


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


class TestTheLegacyKeyIsReadJustAsCarefully:
    """The pre-0.3.0 delimiter key, which is a migration path by definition.

    A file holding legacy keys was written by an older version of the tool.
    That is precisely the population where a record can be a shape the current
    model rejects, so it is the last place that should raise.
    """

    @pytest.fixture
    def store_with_a_damaged_legacy_record(self, tmp_path):
        store = BaselineStore(str(tmp_path / "baselines"))
        path = store._get_file_path("sales")
        path.write_text(
            json.dumps({_identity()._legacy_key(): {"identity": "not-an-object"}}),
            encoding="utf-8",
        )
        return store

    def test_load_treats_it_as_absent(self, store_with_a_damaged_legacy_record, caplog):
        with caplog.at_level("ERROR"):
            assert store_with_a_damaged_legacy_record.load(_identity()) is None
        assert "treating it as absent" in caplog.text

    def test_and_names_the_legacy_key_it_could_not_read(
        self, store_with_a_damaged_legacy_record, caplog
    ):
        """The delimiter key, not the canonical one: an operator has to be
        able to find the offending line in the file."""
        with caplog.at_level("ERROR"):
            store_with_a_damaged_legacy_record.load(_identity())

        assert _identity()._legacy_key() in caplog.text
        assert _identity().to_key() not in caplog.text

    def test_a_sound_legacy_record_still_migrates(self, tmp_path):
        """Guard against over-fixing: the branch must still do its job.

        `save` writes canonical keys, so the legacy file is built by hand from
        a real `Baseline` -- dumped by the model rather than typed out, which
        is the mistake the module docstring above is about.
        """
        store = BaselineStore(str(tmp_path / "baselines"))
        path = store._get_file_path("sales")
        path.write_text(
            json.dumps(
                {_identity()._legacy_key(): _baseline().model_dump(mode="json")}
            ),
            encoding="utf-8",
        )

        loaded = store.load(_identity())

        assert loaded is not None
        assert loaded.identity == _identity()
        assert loaded.stats.mean == 1.5

    def test_a_legacy_record_for_a_different_metric_is_not_returned(self, tmp_path):
        """The delimiter key was not injective, which is why the branch
        re-checks the identity inside the record rather than trusting the key.
        A parse failure must not be allowed to skip that check."""
        store = BaselineStore(str(tmp_path / "baselines"))
        path = store._get_file_path("sales")
        other = _baseline().model_dump(mode="json")
        other["identity"]["metric_name"] = "null_percentage"
        path.write_text(
            json.dumps({_identity()._legacy_key(): other}), encoding="utf-8"
        )

        assert store.load(_identity()) is None

    def test_the_damaged_record_does_not_break_the_listing_either(
        self, store_with_a_damaged_legacy_record
    ):
        assert store_with_a_damaged_legacy_record.list_baselines("sales") == []
