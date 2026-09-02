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
