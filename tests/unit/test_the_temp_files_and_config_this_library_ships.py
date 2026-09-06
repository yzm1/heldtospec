"""The other half of `heldtospec.testing`: the files it writes.

Four helpers write a file to disk for a plugin author's test to read back --
three data formats and a configuration. None of them was tested, and
`create_temp_config` is the one that matters most, because it is not a
serialiser. It is a small translation layer with four shorthands in it, and a
shorthand that translates to the wrong thing produces a config that loads
cleanly and describes a validation the caller did not write.

The oracle for the config helper is the product's own loader. Asserting that
the YAML contains the keys we expect only checks this module against itself;
asserting that `ConfigLoader` reads it back into the tasks and sources the
caller asked for checks it against the thing it exists to feed. Both are
here, because the loader alone would accept a config that silently dropped a
metric -- so the shapes are pinned as well as the round trip.

The shorthands, each of which is a place a wrong answer would be quiet:

- `sources={"data": {"path": ...}}` becomes a named source with one file. A
  legacy `type: csv` is dropped, because file type comes from the extension
  and `FileSource` has never accepted the field.
- `source:` on a task becomes `dataset:`, and `metrics:` becomes `checks:`.
  Both are the names the config schema actually uses.
- `{"metric": "row_count"}` becomes the bare string `row_count`, while
  `{"metric": "null_percentage", "column": "a"}` becomes a name/parameters
  pair. The difference is whether there is anything but the name.
- `checks=` is a second task list, not a root key, and is concatenated with
  `tasks=`.

One mutant of `create_sample_dataframe` is equivalent: `if nulls > 0` guards
work that does nothing when the fraction is zero, since `int(rows * 0.0)` is
zero and sampling zero indices changes nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest
import yaml
from pydantic import ValidationError

from heldtospec.config import ConfigLoader
from heldtospec.testing import (
    create_sample_dataframe,
    create_temp_config,
    create_temp_csv,
    create_temp_json,
    create_temp_parquet,
)

FRAME = pl.DataFrame({"id": [1, 2, 3], "value": [10.0, 20.0, 30.0]})


class TestTheDataFilesItWrites:
    def test_a_csv_round_trips(self, tmp_path: Path):
        path = create_temp_csv(FRAME, tmp_dir=tmp_path)

        assert path.parent == tmp_path
        assert pl.read_csv(path).equals(FRAME)

    def test_a_csv_can_be_written_from_a_plain_dict(self, tmp_path: Path):
        path = create_temp_csv({"id": [1, 2]}, filename="rows.csv", tmp_dir=tmp_path)

        assert path.name == "rows.csv"
        assert pl.read_csv(path)["id"].to_list() == [1, 2]

    def test_a_parquet_round_trips_with_its_dtypes(self, tmp_path: Path):
        """Parquet is the format that carries a schema, which is most of why
        a plugin author would reach for it."""
        path = create_temp_parquet(FRAME, tmp_dir=tmp_path)

        read_back = pl.read_parquet(path)

        assert read_back.equals(FRAME)
        assert read_back.schema == FRAME.schema

    def test_a_json_file_holds_what_it_was_given(self, tmp_path: Path):
        path = create_temp_json([{"id": 1}, {"id": 2}], tmp_dir=tmp_path)

        assert json.loads(path.read_text()) == [{"id": 1}, {"id": 2}]

    def test_each_default_filename_carries_its_own_extension(self, tmp_path: Path):
        """The extension is not decoration here: the product infers file type
        from it, so a default that named the wrong one would produce files
        the loader misreads."""
        assert create_temp_csv(FRAME, tmp_dir=tmp_path).suffix == ".csv"
        assert create_temp_json({}, tmp_dir=tmp_path).suffix == ".json"
        assert create_temp_parquet(FRAME, tmp_dir=tmp_path).suffix == ".parquet"

    def test_the_sample_frame_can_be_written_and_read(self, tmp_path: Path):
        frame = create_sample_dataframe(rows=5, seed=1).collect()
        path = create_temp_parquet(frame, tmp_dir=tmp_path)

        assert pl.read_parquet(path).height == 5


class TestTheSampleFrameItself:
    def test_a_partial_null_fraction_nulls_that_share_of_the_rows(self):
        """`int(rows * nulls)`, and the fixture is chosen so that the wrong
        arithmetic is visible rather than merely different: 10 rows at 0.4 is
        4 nulls, where dividing would ask for 25 out of 10 and raise."""
        frame = create_sample_dataframe(
            rows=10, columns={"id": "int"}, nulls=0.4, seed=1
        ).collect()

        assert frame["id"].null_count() == 4

    def test_a_generated_date_falls_in_the_year_it_starts_from(self):
        """The offset is added to the start date, not subtracted from it."""
        frame = create_sample_dataframe(
            rows=20, columns={"when": "date"}, seed=1
        ).collect()

        assert all(value.year in (2020, 2021) for value in frame["when"].to_list())

    def test_a_null_fraction_outside_the_unit_interval_is_refused(self):
        with pytest.raises(ValueError):
            create_sample_dataframe(rows=5, nulls=1.5)

    def test_the_default_columns_are_the_documented_three(self):
        frame = create_sample_dataframe(rows=3, seed=1)

        assert list(frame.collect_schema()) == ["id", "value", "category"]


class TestTheConfigItWrites:
    """Each shorthand, checked against the loader that has to read it."""

    @staticmethod
    def _write(tmp_path: Path, **kwargs) -> Path:
        return create_temp_config(tmp_dir=tmp_path, **kwargs)

    @staticmethod
    def _yaml(path: Path) -> dict:
        return yaml.safe_load(path.read_text())

    def test_the_product_loads_what_the_helper_wrote(self, tmp_path: Path):
        """The oracle that matters. A helper for writing test configs that
        writes configs the product rejects is worse than no helper."""
        path = self._write(
            tmp_path,
            sources={"data": {"path": "d.csv"}},
            tasks=[
                {"name": "t", "source": "data", "metrics": [{"metric": "row_count"}]}
            ],
        )

        config = ConfigLoader().load_configs([path])

        assert [source.name for source in config.data_sources] == ["data"]
        assert [task.name for task in config.analysis_tasks] == ["t"]
        assert config.analysis_tasks[0].data_source_name == "data"

    def test_a_bare_path_becomes_a_named_source_with_one_file(self, tmp_path: Path):
        written = self._yaml(self._write(tmp_path, sources={"data": {"path": "d.csv"}}))

        assert written["sources"][0]["name"] == "data"
        assert written["sources"][0]["files"][0]["path"] == "d.csv"
        assert written["sources"][0]["files"][0]["alias"] == "data"

    def test_a_legacy_type_field_is_dropped(self, tmp_path: Path):
        """`FileSource` has never accepted it; the type comes from the
        extension. Left in, it fails validation."""
        written = self._yaml(
            self._write(tmp_path, sources={"data": {"type": "csv", "path": "d.csv"}})
        )

        assert "type" not in written["sources"][0]["files"][0]

    def test_a_source_that_already_names_its_files_is_passed_through(
        self, tmp_path: Path
    ):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={
                    "data": {
                        "files": [
                            {"path": "a.csv", "alias": "a"},
                            {"path": "b.csv", "alias": "b"},
                        ]
                    }
                },
            )
        )

        assert written["sources"][0]["name"] == "data"
        assert [f["path"] for f in written["sources"][0]["files"]] == [
            "a.csv",
            "b.csv",
        ]

    def test_the_files_form_requires_an_alias_the_shorthand_supplies(
        self, tmp_path: Path
    ):
        """Recorded, not endorsed. `{"path": "a.csv"}` is a complete source
        in the shorthand form, where the helper defaults the alias to the
        source name, and the identical dict inside `files:` is refused --
        with a raw five-error Pydantic dump out of a test helper. The
        asymmetry is a rough edge in the helper's API rather than a defect in
        what it writes, so it is pinned here rather than changed."""
        with pytest.raises(ValidationError):
            self._write(tmp_path, sources={"data": {"files": [{"path": "a.csv"}]}})

    def test_source_becomes_dataset_and_metrics_become_checks(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "t", "source": "data", "metrics": ["row_count"]}],
            )
        )
        task = written["validate"][0]

        assert task["dataset"] == "data"
        assert task["checks"] == ["row_count"]

    def test_a_metric_with_no_parameters_becomes_its_bare_name(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[
                    {
                        "name": "t",
                        "source": "data",
                        "metrics": [{"metric": "row_count"}],
                    }
                ],
            )
        )

        assert written["validate"][0]["checks"] == ["row_count"]

    def test_a_metric_with_parameters_keeps_them_under_parameters(self, tmp_path: Path):
        """The other side of the same branch, and the reason the two cases
        need separate tests: they produce different *shapes*, a string and a
        mapping, not different values of one shape."""
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[
                    {
                        "name": "t",
                        "source": "data",
                        "metrics": [{"metric": "null_percentage", "column": "a"}],
                    }
                ],
            )
        )

        assert written["validate"][0]["checks"] == [
            {"name": "null_percentage", "parameters": {"column": "a"}}
        ]

    def test_a_metric_that_is_already_a_string_is_left_alone(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "t", "source": "data", "metrics": ["mean"]}],
            )
        )

        assert written["validate"][0]["checks"] == ["mean"]

    def test_checks_is_a_second_task_list_and_both_are_kept(self, tmp_path: Path):
        """It was an undocumented second task list in the legacy signature.
        Two entries rather than one on each side, so dropping either list is
        visible in the order as well as the count."""
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "first", "source": "data"}],
                checks=[{"name": "second", "source": "data"}],
            )
        )

        assert [task["name"] for task in written["validate"]] == ["first", "second"]

    def test_a_task_without_a_scope_gets_the_table_scope(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "t", "source": "data"}],
            )
        )

        assert written["validate"][0]["scope"] == "table"

    def test_an_explicit_scope_survives(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "t", "source": "data", "scope": "each_column"}],
            )
        )

        assert written["validate"][0]["scope"] == "each_column"

    def test_outputs_are_written_through(self, tmp_path: Path):
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                outputs=[{"type": "json", "path": "o.json"}],
            )
        )

        assert written["outputs"] == [{"type": "json", "path": "o.json"}]

    def test_no_outputs_is_an_empty_list_not_a_missing_key(self, tmp_path: Path):
        written = self._yaml(self._write(tmp_path, sources={"data": {"path": "d.csv"}}))

        assert written["outputs"] == []

    def test_a_metric_already_in_canonical_form_is_passed_through(self, tmp_path: Path):
        """The shorthand converts `{"metric": ...}`; anything else it must
        leave alone. Tightening that guard reaches `raw["metric"]` on a dict
        that has no such key, so the canonical form -- the one the config
        schema actually documents -- raises a KeyError out of the helper."""
        written = self._yaml(
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[
                    {
                        "name": "t",
                        "source": "data",
                        "metrics": [
                            {"name": "null_percentage", "parameters": {"column": "a"}}
                        ],
                    }
                ],
            )
        )

        assert written["validate"][0]["checks"] == [
            {"name": "null_percentage", "parameters": {"column": "a"}}
        ]

    def test_naming_the_dataset_twice_is_refused_not_resolved(self, tmp_path: Path):
        """`source` is renamed to `dataset` only when there is no `dataset`
        already, so a task carrying both is left with an unknown key and
        refused. Relaxing the guard would let one silently overwrite the
        other, and the caller would never learn which of the two they wrote
        actually ran.

        Recorded as-is: refusing is right, but the message is a bare Pydantic
        extra-field error rather than one naming the conflict."""
        with pytest.raises(ValidationError):
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[{"name": "t", "source": "data", "dataset": "data"}],
            )

    def test_naming_the_metric_list_twice_is_refused_too(self, tmp_path: Path):
        with pytest.raises(ValidationError):
            self._write(
                tmp_path,
                sources={"data": {"path": "d.csv"}},
                tasks=[
                    {
                        "name": "t",
                        "dataset": "data",
                        "metrics": ["mean"],
                        "checks": ["row_count"],
                    }
                ],
            )
