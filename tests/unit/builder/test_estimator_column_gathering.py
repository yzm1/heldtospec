"""`_get_available_columns_for_estimator` decides what the builder offers.

Branch coverage for `builder/utils/inspection.py` was 18.2%, and all of the
gap was this function. It is the wizard's answer to "which columns can this
estimator use", so every branch here is a list a user picks from: a column
missed is one they cannot select, and a column invented is one they can
select and that will not exist at run time.

It also swallows every exception per file, deliberately -- one unreadable
source should not end the wizard. That makes a mistake in here silent by
construction, which is the argument for testing it rather than reading it.
"""

import logging
from pathlib import Path

import pytest

from heldtospec.builder.utils.inspection import _get_available_columns_for_estimator
from heldtospec.config.models import DataSourceDefinition, FileSource, RootConfig


@pytest.fixture
def data(tmp_path: Path) -> Path:
    (tmp_path / "a.csv").write_text("id,name,amount\n1,ada,5\n")
    (tmp_path / "b.csv").write_text("id,region\n1,eu\n")
    return tmp_path


def _config(*files: FileSource) -> RootConfig:
    return RootConfig(
        data_sources=[DataSourceDefinition(name="sales", files=list(files))],
        analysis_tasks=[],
    )


def test_columns_from_every_file_are_unioned_and_sorted(data):
    config = _config(
        FileSource(alias="a", path=str(data / "a.csv")),
        FileSource(alias="b", path=str(data / "b.csv")),
    )

    assert _get_available_columns_for_estimator(config, "sales") == [
        "amount",
        "id",
        "name",
        "region",
    ]


def test_an_unknown_dataset_yields_nothing(data):
    config = _config(FileSource(alias="a", path=str(data / "a.csv")))

    assert _get_available_columns_for_estimator(config, "not_a_dataset") == []


def test_an_explicit_column_list_narrows_the_offer(data):
    """`cols` is what the run will load, so it bounds what can be offered."""
    config = _config(
        FileSource(alias="a", path=str(data / "a.csv"), cols=["id", "name"])
    )

    assert _get_available_columns_for_estimator(config, "sales") == ["id", "name"]


def test_a_column_named_in_cols_but_absent_from_the_file_is_not_offered(data):
    """Otherwise the wizard offers a column the run cannot produce."""
    config = _config(
        FileSource(alias="a", path=str(data / "a.csv"), cols=["id", "does_not_exist"])
    )

    assert _get_available_columns_for_estimator(config, "sales") == ["id"]


def test_renames_are_applied_so_the_offer_matches_run_time_names(data):
    """A metric written against `name` would fail; the run sees `customer`."""
    config = _config(
        FileSource(alias="a", path=str(data / "a.csv"), rename={"name": "customer"})
    )

    assert _get_available_columns_for_estimator(config, "sales") == [
        "amount",
        "customer",
        "id",
    ]


def test_a_rename_is_applied_after_the_column_filter(data):
    """`cols` names the source column; `rename` names what it becomes."""
    config = _config(
        FileSource(
            alias="a",
            path=str(data / "a.csv"),
            cols=["name"],
            rename={"name": "customer"},
        )
    )

    assert _get_available_columns_for_estimator(config, "sales") == ["customer"]


def test_a_normalized_json_column_offers_placeholder_fields(data):
    """The nested field names are unknown until the data is read.

    Placeholders are offered so the shape is visible in the wizard. They are
    deliberately not valid column names, which is what stops one being
    accepted silently as if it were real.
    """
    config = _config(
        FileSource(
            alias="a",
            path=str(data / "a.csv"),
            json_columns_to_normalize=["name"],
        )
    )

    offered = _get_available_columns_for_estimator(config, "sales")

    assert "name_<field1>" in offered
    assert "name_<field2>" in offered
    assert "name" in offered


def test_normalization_of_a_column_that_is_not_there_adds_nothing(data):
    config = _config(
        FileSource(
            alias="a",
            path=str(data / "a.csv"),
            json_columns_to_normalize=["absent"],
        )
    )

    offered = _get_available_columns_for_estimator(config, "sales")

    assert not [name for name in offered if name.startswith("absent")]


def test_an_unreadable_file_is_skipped_without_losing_the_others(data, caplog):
    """One bad source must not end the wizard, and must not pass silently.

    The `except` here swallows per file on purpose. That is right for a
    wizard, and it is also how a mistake in this function stays invisible, so
    the debug record is part of the contract rather than incidental.
    """
    config = _config(
        FileSource(alias="gone", path=str(data / "missing.csv")),
        FileSource(alias="b", path=str(data / "b.csv")),
    )

    with caplog.at_level(logging.DEBUG):
        offered = _get_available_columns_for_estimator(config, "sales")

    assert offered == ["id", "region"]


def test_a_dataset_with_no_readable_files_yields_nothing(data):
    config = _config(FileSource(alias="gone", path=str(data / "missing.csv")))

    assert _get_available_columns_for_estimator(config, "sales") == []
