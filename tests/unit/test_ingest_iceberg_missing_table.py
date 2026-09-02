"""A missing Iceberg table surfaced as a bare FileNotFoundError at collect time.

`pl.scan_iceberg()` builds a lazy plan and does not touch the filesystem until
collected, so the error escaped the loader's try/except - the one that exists to
turn exactly this into a `DataIngestError`:

    pl.scan_iceberg("/nonexistent/table")  -> LazyFrame, no error
    .collect()                             -> FileNotFoundError: Failed to open
                                              local file '.../metadata/...'

`delta.py` already checked eagerly for this reason and says so in a comment;
`iceberg.py` did not. Same shape, one sibling fixed and one not.
"""

import pytest

from heldtospec.errors import DataIngestError


@pytest.fixture
def iceberg_module(monkeypatch):
    """`pyiceberg` is an optional extra and is absent in most environments, so
    `read_iceberg` raises ImportError before reaching the path check. Substitute
    the guard to exercise the check itself."""
    import heldtospec.ingest.iceberg as module

    monkeypatch.setattr(module, "pyiceberg", object())
    module.read_iceberg.cache_clear()
    return module


class TestPolarsDefersTheFilesystemTouch:
    """The premise, measured rather than assumed - and pinned, because the fix
    is only needed while `scan_iceberg` stays lazy about a missing table."""

    def test_scan_does_not_raise_for_a_missing_table(self):
        import polars as pl

        assert pl.scan_iceberg("/nonexistent/table") is not None

    def test_the_error_appears_only_on_collect(self):
        import polars as pl

        with pytest.raises(Exception) as exc:
            pl.scan_iceberg("/nonexistent/table").collect()
        assert "FileNotFound" in type(exc.value).__name__ or "No such file" in str(
            exc.value
        )


class TestAMissingLocalTableIsReportedByTheLoader:
    def test_it_raises_a_data_ingest_error(self, iceberg_module, tmp_path):
        with pytest.raises(DataIngestError, match="Iceberg table not found"):
            iceberg_module.read_iceberg(str(tmp_path / "absent"))

    def test_the_message_names_the_path(self, iceberg_module, tmp_path):
        missing = tmp_path / "absent"
        with pytest.raises(DataIngestError) as exc:
            iceberg_module.read_iceberg(str(missing))
        assert str(missing) in str(exc.value)

    def test_a_file_uri_is_checked_too(self, iceberg_module, tmp_path):
        with pytest.raises(DataIngestError, match="not found"):
            iceberg_module.read_iceberg(f"file://{tmp_path / 'absent'}")


class TestRemotePathsAreLeftToTheBackend:
    """`os.path.exists("s3://...")` is always false, so an eager check would
    reject every object-store table. `delta.py` records the same reasoning."""

    @pytest.mark.parametrize(
        "uri", ["s3://bucket/table", "gs://bucket/table", "az://c/t"]
    )
    def test_an_object_store_uri_is_not_rejected_eagerly(self, iceberg_module, uri):
        try:
            iceberg_module.read_iceberg(uri)
        except DataIngestError as exc:
            assert "not found at path" not in str(exc), (
                f"{uri} was rejected by the local existence check"
            )
        except Exception:
            pass  # backend/credential failures are the backend's to report

    def test_a_windows_drive_letter_counts_as_local(self, iceberg_module):
        """`len(scheme) == 1` guards against urlparse reading `C:` as a scheme."""
        with pytest.raises(DataIngestError, match="not found"):
            iceberg_module.read_iceberg(r"C:\nonexistent\table")


class TestAnExistingPathReachesPolars:
    def test_the_check_does_not_block_a_real_directory(self, iceberg_module, tmp_path):
        """The guard: the fix must not refuse tables that are present.

        An existing but empty directory gets past the check and returns a
        LazyFrame - `scan_iceberg` stays lazy, which is the whole reason the
        eager check is needed for the *missing* case.
        """
        import polars as pl

        table = tmp_path / "t"
        table.mkdir()
        assert isinstance(iceberg_module.read_iceberg(str(table)), pl.LazyFrame)
