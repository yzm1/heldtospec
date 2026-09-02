"""The built-in category column must carry useful registry metadata."""

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import MetricCategory, get_all_metadata


def test_every_core_metric_has_a_specific_category():
    discover_and_load_all_metrics()
    core = {
        name: metadata
        for name, metadata in get_all_metadata().items()
        if metadata.callable.__module__.startswith("heldtospec.metrics.")
    }

    assert len(core) == 83
    uncategorized = sorted(
        name for name, metadata in core.items() if metadata.category == "other"
    )
    assert not uncategorized


def test_builtin_module_taxonomy_is_visible_to_users():
    discover_and_load_all_metrics()
    metadata = get_all_metadata()

    assert metadata["column_mean"].category == MetricCategory.BASIC_STATS.value
    assert (
        metadata["column_null_percentage"].category == MetricCategory.COMPLETENESS.value
    )
    assert metadata["duplicate_row_count"].category == MetricCategory.UNIQUENESS.value
    assert metadata["pearson_r"].category == MetricCategory.CORRELATION.value
    assert metadata["regex_match"].category == MetricCategory.VALIDITY.value
    assert (
        metadata["research_source_url_validity"].category
        == MetricCategory.NETWORK.value
    )
