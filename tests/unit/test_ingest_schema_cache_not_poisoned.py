"""A run using `cols:` narrowed every later run on the same file.

`read_tsv` and `read_jsonl` pruned columns before `ingest/core.py` read
`original_schema`, so core cached a schema that was not the file's. That cache
lives in `~/.cache/heldtospec/schemas` and outlives the process:

    clean cache, no cols        -> ['id', 'name']
    run 1: cols: [id]           -> exit 0, caches ['id']
    run 2: no cols, checks name -> the column is gone

The same duplicate select also raised polars' own error for a bad `cols:`,
pre-empting the message core already produces - which names the alias, the file
and the closest match.
"""

import pathlib

import pytest


@pytest.fixture
def isolated_cache(tmp_path, monkeypatch):
    """The cache is global and on disk; give each test its own."""
    from heldtospec import schema_cache as sc

    monkeypatch.setattr(sc.SCHEMA_CACHE, "cache_dir", tmp_path / "schemas")
    (tmp_path / "schemas").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sc.SCHEMA_CACHE, "enabled", True)
    return sc.SCHEMA_CACHE


@pytest.fixture
def jsonl_file(tmp_path):
    path = tmp_path / "d.jsonl"
    path.write_text(
        '{"id":1,"name":"alice"}\n{"id":2,"name":"bob"}\n', encoding="utf-8"
    )
    return path


@pytest.fixture
def tsv_file(tmp_path):
    path = tmp_path / "d.tsv"
    path.write_text("id\tname\n1\talice\n2\tbob\n", encoding="utf-8")
    return path


class TestTheLoaderReportsTheFilesRealSchema:
    """Whatever `columns` is passed, the loader must not narrow what it returns
    - core selects afterwards and caches what the loader hands back."""

    def test_jsonl_ignores_columns(self, jsonl_file, isolated_cache):
        from heldtospec.ingest.jsonl import read_jsonl

        assert read_jsonl(str(jsonl_file), ("id",)).collect_schema().names() == [
            "id",
            "name",
        ]

    def test_tsv_ignores_columns(self, tsv_file, isolated_cache):
        from heldtospec.ingest.tsv import read_tsv

        assert read_tsv(str(tsv_file), ("id",)).collect_schema().names() == [
            "id",
            "name",
        ]

    def test_a_column_that_does_not_exist_does_not_raise_in_the_loader(
        self, tsv_file, isolated_cache
    ):
        """core reports it, with the full column list and a suggestion."""
        from heldtospec.ingest.tsv import read_tsv

        assert read_tsv(str(tsv_file), ("id", "nope")).collect_schema().names() == [
            "id",
            "name",
        ]


def _config(
    tmp_path: pathlib.Path, data: pathlib.Path, name: str, cols: str, metric_col: str
):
    path = tmp_path / name
    path.write_text(
        f"sources:\n  - name: s\n    files: [{{alias: main, path: {data}{cols}}}]\n"
        f"validate:\n  - name: t\n    dataset: s\n    scope: each_column\n"
        f"    columns: {{{metric_col}: [column_null_percentage]}}\n",
        encoding="utf-8",
    )
    return path


class TestAPrunedRunDoesNotNarrowTheNextOne:
    @pytest.mark.parametrize("fixture", ["jsonl_file", "tsv_file"])
    def test_a_later_run_still_sees_every_column(
        self, request, fixture, tmp_path, isolated_cache
    ):
        import heldtospec

        data = request.getfixturevalue(fixture)
        pruned = _config(tmp_path, data, "a.yaml", ", cols: [id]", "id")
        full = _config(tmp_path, data, "b.yaml", "", "name")

        assert heldtospec.validate(pruned).exit_code == 0
        second = heldtospec.validate(full)
        assert second.exit_code == 0, (
            "a previous run with `cols:` narrowed this one; "
            f"results: {second.results.to_dicts()}"
        )
        assert second.results["metric"].to_list() == ["column_null_percentage"]

    def test_the_cached_schema_is_the_files_own(
        self, jsonl_file, tmp_path, isolated_cache
    ):
        import heldtospec

        heldtospec.validate(
            _config(tmp_path, jsonl_file, "a.yaml", ", cols: [id]", "id")
        )
        cached = isolated_cache.get(str(jsonl_file))
        if cached is not None:
            assert list(cached.names()) == ["id", "name"], (
                f"a pruned schema was cached: {list(cached.names())}"
            )


class TestABadColsIsReportedByHeldToSpecNotPolars:
    @pytest.mark.parametrize("fixture", ["jsonl_file", "tsv_file"])
    def test_the_message_names_the_alias_and_the_full_column_list(
        self, request, fixture, tmp_path, isolated_cache, caplog
    ):
        """A source-load failure never reaches `result.results`, so the message
        is asserted where it is actually delivered.

        Since `572a3e4` moved validation ahead of execution, a bad `cols:` is a
        preflight failure and propagates out of `heldtospec.validate()` rather than
        being folded into a non-zero `exit_code`. Both properties this test
        exists for survive that move - the run is not green, and the message
        names the alias and the real column list - so they are asserted against
        the raised error as well as the log.
        """
        import heldtospec
        from heldtospec.errors import HeldToSpecError

        data = request.getfixturevalue(fixture)
        with caplog.at_level("ERROR"):
            with pytest.raises(HeldToSpecError) as raised:
                heldtospec.validate(
                    _config(
                        tmp_path, data, "bad.yaml", ", cols: [id, nonexistent]", "id"
                    )
                )

        # The message must be heldtospec's, wherever it is delivered.
        delivered = f"{raised.value}\n{caplog.text}"
        assert "requested column(s) not present" in delivered
        assert "Available: id, name" in delivered
        assert "unable to find column" not in delivered, (
            "polars' own error pre-empted heldtospec's"
        )

    def test_a_valid_cols_still_prunes(self, tsv_file, tmp_path, isolated_cache):
        """The guard: deferring selection must not stop it happening."""
        import heldtospec

        result = heldtospec.validate(
            _config(tmp_path, tsv_file, "ok.yaml", ", cols: [id]", "id")
        )
        assert result.exit_code == 0
        assert result.results["column"].to_list() == ["id"]
