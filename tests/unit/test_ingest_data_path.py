import polars as pl
import pytest

from heldtospec.ingest.utils import _apply_data_path


def test_apply_data_path_simple():
    """Test simple struct navigation."""
    data = {"a": {"b": 1}}
    df = pl.DataFrame([data])
    lf = df.lazy()

    result = _apply_data_path(lf, "a.b").collect()
    assert result.columns == ["b"]
    assert result["b"][0] == 1


def test_apply_data_path_list_explode():
    """Test navigating to a list of structs and exploding."""
    data = {"results": {"items": [{"val": 1}, {"val": 2}]}}
    df = pl.DataFrame([data])
    lf = df.lazy()

    result = _apply_data_path(lf, "results.items").collect()
    assert result.shape == (2, 1)
    assert "val" in result.columns
    assert result["val"].to_list() == [1, 2]


def test_apply_data_path_invalid():
    """An unresolvable path stops the load.

    This test ASSERTED THE DEFECT - its docstring read "Test invalid path
    returns original frame", and that is exactly what made a typo dangerous:
    the un-navigated frame was handed back and every metric measured the wrong
    shape, while the run exited 0.

        correct data_path  -> (0, {('column_cardinality', 'id'): 3})
        typo'd data_path   -> (0, {('column_cardinality', 'results'): 1})
    """
    from heldtospec.errors import DataIngestError

    df = pl.DataFrame([{"a": 1}])

    with pytest.raises(DataIngestError, match="b.c"):
        _apply_data_path(df.lazy(), "b.c")


def test_apply_data_path_empty_list():
    """Test empty list handling."""
    data = {"items": []}
    df = pl.DataFrame([data], schema={"items": pl.List(pl.Struct({"val": pl.Int64}))})
    lf = df.lazy()

    result = _apply_data_path(lf, "items").collect()
    # Should be empty but have the columns from the struct if possible, or just empty
    # If list is empty, explode results in 0 rows.
    assert result.height == 0
    assert "val" in result.columns


# --- Added by the ingest/utils.py audit -------------------------------------
#
# `_apply_data_path` returned the original, un-navigated frame when the path
# did not resolve. A typo silently changed what was being checked:
#
#     correct data_path  -> (0, {('column_cardinality', 'id'): 3})
#     typo'd data_path   -> (0, {('column_cardinality', 'results'): 1})
#
# Three rows of items became one row of the raw wrapper, every metric measured
# something else entirely, and the run still exited 0. The failure was logged
# with a full traceback, which is no help at all to CI reading an exit code.


NESTED = {"results": {"items": [{"id": 1}, {"id": 2}, {"id": 3}]}}


def _run(tmp_path, data_path):
    import json

    import heldtospec

    (tmp_path / "f.json").write_text(json.dumps(NESTED), encoding="utf-8")
    config = tmp_path / "c.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/f.json, data_path: {data_path}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_cardinality]
""",
        encoding="utf-8",
    )
    return heldtospec.validate(config)


class TestAnUnresolvableDataPathStops:
    def test_a_typo_does_not_produce_a_green_run(self, tmp_path):
        from heldtospec.errors import DataIngestError

        with pytest.raises(DataIngestError, match="results.itemss"):
            _run(tmp_path, "results.itemss")

    def test_a_correct_path_still_navigates(self, tmp_path):
        """The risk of the change is breaking paths that worked."""
        result = _run(tmp_path, "results.items")
        assert result.exit_code == 0
        row = result.results.row(0, named=True)
        assert row["column"] == "id"
        assert row["value"] == 3

    def test_the_error_names_the_path_and_what_was_available(self, tmp_path):
        import json

        import polars as pl

        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.utils import _apply_data_path

        frame = pl.DataFrame({"results": [json.dumps(NESTED["results"])]}).lazy()
        with pytest.raises(DataIngestError) as exc:
            _apply_data_path(frame, "results.itemss")
        message = str(exc.value)
        assert "results.itemss" in message
        assert "results" in message  # names what is actually there

    def test_a_path_into_a_non_struct_stops(self, tmp_path):
        import polars as pl

        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.utils import _apply_data_path

        frame = pl.DataFrame({"a": [1, 2, 3]}).lazy()
        with pytest.raises(DataIngestError):
            _apply_data_path(frame, "a.b.c")
