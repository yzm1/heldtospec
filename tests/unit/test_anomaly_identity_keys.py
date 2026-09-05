import json

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.models import Baseline, BaselineStats, MetricIdentity


def test_metric_identity_key_is_injective_across_separator_boundaries():
    dataset_contains_separator = MetricIdentity(
        dataset="sales::daily", check_name="quality", metric_name="row_count"
    )
    check_contains_separator = MetricIdentity(
        dataset="sales", check_name="daily::quality", metric_name="row_count"
    )

    assert (
        dataset_contains_separator._legacy_key()
        == check_contains_separator._legacy_key()
    )
    assert dataset_contains_separator.to_key() != check_contains_separator.to_key()


def test_metric_identity_key_is_stable_across_tag_order():
    first = MetricIdentity(
        dataset="sales",
        check_name="quality",
        metric_name="row_count",
        tags={"region": "west", "tier": "gold"},
    )
    second = first.model_copy(update={"tags": {"tier": "gold", "region": "west"}})

    assert first.to_key() == second.to_key()


def test_baseline_store_reads_and_migrates_a_legacy_identity_key(tmp_path):
    identity = MetricIdentity(
        dataset="sales", check_name="quality", metric_name="row_count"
    )
    baseline = Baseline(identity=identity, stats=BaselineStats(sample_count=3))
    store = BaselineStore(str(tmp_path))
    path = store._get_file_path(identity.dataset)
    path.write_text(
        json.dumps({identity._legacy_key(): baseline.model_dump(mode="json")}),
        encoding="utf-8",
    )

    assert store.load(identity) == baseline

    store.save(baseline)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert identity.to_key() in stored
    assert identity._legacy_key() not in stored


class TestSavingBesideALegacyRecord:
    """`save` deletes the legacy entry it supersedes, and only that one.

    The migration in `test_baseline_store_reads_and_migrates_a_legacy_identity_key`
    is the happy path: the legacy key holds the same metric, so removing it
    after writing the canonical key loses nothing.

    The refusals are what make that safe, and neither was tested. The legacy
    key is not injective -- the first test in this file is the proof -- so a
    legacy entry under the key `save` is about to delete may belong to a
    *different* metric, whose history would then be gone with no error and no
    log line. And a legacy entry that cannot be parsed at all cannot be shown
    to be superseded, so it is not the caller's to delete either.

    Both are guarded by one condition, and a mutation that turned its `and`
    into an `or` survived the suite.
    """

    #: A real collision, not an invented one: these two identities join to the
    #: same delimiter key because the separator falls in different places, and
    #: they share a dataset, so they share a file.
    MINE = MetricIdentity(
        dataset="sales", check_name="quality::daily", metric_name="row_count"
    )
    THEIRS = MetricIdentity(
        dataset="sales", check_name="quality", metric_name="daily::row_count"
    )

    def _store_with_legacy_entry(self, tmp_path, value):
        store = BaselineStore(str(tmp_path))
        path = store._get_file_path(self.MINE.dataset)
        path.write_text(json.dumps({self.MINE._legacy_key(): value}), encoding="utf-8")
        return store, path

    def test_the_collision_this_class_relies_on_is_real(self):
        """Guard: if the keys stopped colliding, the test below would pass
        while exercising nothing."""
        assert self.MINE._legacy_key() == self.THEIRS._legacy_key()
        assert self.MINE.to_key() != self.THEIRS.to_key()

    def test_another_metrics_history_under_the_same_key_is_kept(self, tmp_path):
        theirs = Baseline(identity=self.THEIRS, stats=BaselineStats(sample_count=9))
        store, path = self._store_with_legacy_entry(
            tmp_path, theirs.model_dump(mode="json")
        )

        store.save(Baseline(identity=self.MINE, stats=BaselineStats(sample_count=3)))

        stored = json.loads(path.read_text(encoding="utf-8"))
        assert self.MINE._legacy_key() in stored, (
            "the legacy entry belongs to a different metric and was deleted"
        )
        assert self.MINE.to_key() in stored

    def test_and_it_is_still_loadable_afterwards(self, tmp_path):
        """The consequence, where its owner would meet it."""
        theirs = Baseline(identity=self.THEIRS, stats=BaselineStats(sample_count=9))
        store, _path = self._store_with_legacy_entry(
            tmp_path, theirs.model_dump(mode="json")
        )

        store.save(Baseline(identity=self.MINE, stats=BaselineStats(sample_count=3)))

        assert store.load(self.THEIRS) == theirs

    def test_an_unparseable_legacy_entry_is_left_alone(self, tmp_path):
        """It cannot be shown to be superseded, so it is not ours to delete --
        and the save itself must still go through."""
        store, path = self._store_with_legacy_entry(
            tmp_path, {"identity": "not-an-object"}
        )

        store.save(Baseline(identity=self.MINE, stats=BaselineStats(sample_count=3)))

        stored = json.loads(path.read_text(encoding="utf-8"))
        assert self.MINE._legacy_key() in stored
        assert self.MINE.to_key() in stored


class TestTheFileNameADatasetMapsTo:
    """Readable prefix, plus a digest that makes the mapping injective.

    The digest alone would be correct and unusable: `.heldtospec/baselines/`
    would be a directory of eight-hex-character files, and finding the one for
    a dataset would mean recomputing a sha256. The prefix is the half a person
    uses, and nothing asserted that it survives.
    """

    def test_hyphens_and_underscores_are_kept(self, tmp_path):
        """The characters real dataset names are built from. Dropping them
        leaves every file named by its digest alone."""
        store = BaselineStore(str(tmp_path))

        assert store._get_file_path("sales_v1").name.startswith("sales_v1-")
        assert store._get_file_path("orders-2024").name.startswith("orders-2024-")

    def test_a_character_that_is_not_safe_is_dropped(self, tmp_path):
        store = BaselineStore(str(tmp_path))

        assert store._get_file_path("sales.v1").name.startswith("salesv1-")

    def test_two_names_that_strip_alike_still_get_different_files(self, tmp_path):
        """Why the digest is there: stripping is not reversible."""
        store = BaselineStore(str(tmp_path))

        assert store._get_file_path("sales.v1") != store._get_file_path("salesv1")

    def test_a_name_with_nothing_safe_in_it_is_not_a_hidden_file(self, tmp_path):
        """`"".join(...)` over `!!!` is empty, and `.json` is invisible to
        `ls` and to the `*.json` glob `list_baselines` uses."""
        store = BaselineStore(str(tmp_path))

        for name in ("", "!!!", "../../etc"):
            assert store._get_file_path(name).name != ".json"
            assert not store._get_file_path(name).name.startswith(".")

    def test_a_traversing_name_stays_inside_the_store(self, tmp_path):
        store = BaselineStore(str(tmp_path))

        path = store._get_file_path("../../etc/passwd")

        assert path.parent == store.storage_path
