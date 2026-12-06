import json
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec import ValidationResult
from heldtospec.output.s3 import S3Output


@pytest.fixture
def mock_fs():
    with patch("fsspec.filesystem") as mock:
        fs_instance = MagicMock()
        mock.return_value = fs_instance
        yield fs_instance


def test_s3_output_json(mock_fs):
    plugin = S3Output()

    # Create test data
    df = pl.DataFrame({"col1": [1, 2], "col2": ["a", "b"]})
    result = ValidationResult(results=df, metadata={"user": "test"})

    config = {"path": "s3://test-bucket/results.json", "format": "json"}

    # Mock open context manager
    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    # Verify fsspec usage
    mock_fs.open.assert_called_with(
        "s3://test-bucket/results.json", "w", encoding="utf-8", compression=None
    )

    # Verify content written
    args, _ = mock_file.write.call_args
    written_json = json.loads(args[0])

    assert written_json["metadata"]["user"] == "test"
    assert written_json["schema_version"] == "2.0"
    assert len(written_json["results"]) == 2
    assert written_json["results"][0]["col1"] == 1


def test_s3_output_csv(mock_fs):
    plugin = S3Output()
    df = pl.DataFrame({"col1": [1], "col2": ["a"]})
    result = ValidationResult(results=df)

    config = {"path": "s3://test-bucket/results.csv", "format": "csv"}

    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    args, _ = mock_file.write.call_args
    content = args[0]
    assert "col1,col2" in content
    assert "1,a" in content


def test_s3_output_compression(mock_fs):
    plugin = S3Output()
    df = pl.DataFrame({"a": [1]})
    result = ValidationResult(results=df)

    config = {"path": "s3://bucket/file.json.gz", "compression": "gzip"}

    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    # Check compression arg passed to fs.open
    mock_fs.open.assert_called_with(
        "s3://bucket/file.json.gz",
        "w",
        encoding="utf-8",
        compression="gzip",  # Should be passed through
    )


class TestTheOptionalDependencyGuardIsOnTheRightImport:
    """The careful `try/except ImportError` was wrapped around `import fsspec`,
    with a message naming `heldtospec[s3]`. But `fsspec` is a **core** dependency -
    it is in `[project] dependencies`, not in the extra - so that guard could
    essentially never fire.

    The package that *is* optional is `s3fs`, which fsspec imports lazily inside
    `filesystem("s3")`. That failure was unguarded and produced fsspec's own
    message::

        ImportError: Install s3fs to access S3
        mentions heldtospec[s3]: False

    So the one error a user in a bare install actually hits was the one with no
    instructions.
    """

    def test_fsspec_is_a_core_dependency_and_s3fs_is_not(self):
        """The property the fix rests on. If `fsspec` ever becomes optional,
        this says so rather than the guard quietly being wrong again."""
        from pathlib import Path

        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import tomli as tomllib

        root = Path(__file__).resolve().parents[2]
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        core = " ".join(data["project"]["dependencies"])
        extra = " ".join(data["project"]["optional-dependencies"]["s3"])
        assert "fsspec" in core
        assert "s3fs" not in core
        assert "s3fs" in extra

    def test_a_missing_s3fs_names_the_extra(self, tmp_path):
        """Run in a subprocess with `s3fs` blocked at import time. The blocker
        prints when it fires, so the test cannot pass by never reaching it."""
        import subprocess
        import sys
        import textwrap

        script = textwrap.dedent(
            """
            import sys

            class Blocker:
                def find_spec(self, name, path=None, target=None):
                    if name == "s3fs":
                        print("BLOCKER_REACHED")
                        raise ImportError("No module named 's3fs'")
                    return None

            sys.meta_path.insert(0, Blocker())

            import polars as pl

            from heldtospec.output.s3 import S3Output

            class Result:
                results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
                metadata = {}
                passed = True
                violations = []

            try:
                S3Output().write(Result(), {"path": "s3://bucket/key.json"})
            except ImportError as exc:
                print("MESSAGE:" + str(exc))
            """
        )
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, timeout=300
        )
        assert "BLOCKER_REACHED" in result.stdout, result.stdout + result.stderr[-400:]
        message = next(
            (
                line[len("MESSAGE:") :]
                for line in result.stdout.splitlines()
                if line.startswith("MESSAGE:")
            ),
            None,
        )
        assert message is not None, result.stdout + result.stderr[-400:]
        assert "heldtospec[s3]" in message, message
        assert "s3fs" in message, message


class TestS3FailuresAreMasked:
    def test_the_endpoint_credentials_are_not_logged(self, caplog):
        import logging
        import unittest.mock as mock

        import fsspec
        import polars as pl
        import pytest

        from heldtospec.output.s3 import S3Output

        class Result:
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            metadata = {}
            passed = True
            violations = []

        def exploding_filesystem(protocol, **kwargs):
            class Boom:
                def open(self, *a, **k):
                    raise OSError(
                        "connect failed for https://admin:hunter2@minio.internal:9000"
                    )

            return Boom()

        with mock.patch.object(fsspec, "filesystem", exploding_filesystem):
            with caplog.at_level(logging.ERROR), pytest.raises(OSError):
                S3Output().write(Result(), {"path": "s3://bucket/key.json"})

        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged"
        assert "hunter2" not in messages, messages
        assert "minio.internal" in messages, messages

    def test_the_masker_is_called_by_this_module(self):
        import inspect

        import heldtospec.output.s3 as module

        code = "\n".join(
            line
            for line in inspect.getsource(module).splitlines()
            if not line.lstrip().startswith("#")
        )
        assert "_mask_credentials(" in code


class TestCompressionKeepsTheKeyTheUserWrote:
    """A property test, not a regression: `compression: gzip` writes gzip bytes
    under the name given, with no `.gz` appended. `plugins.py` appends `.gz` for
    the same option - the divergence is recorded as IC-83 rather than silently
    resolved, because renaming an S3 key the user wrote out explicitly is the
    worse of the two surprises."""

    def test_gzip_compresses_but_does_not_rename(self, tmp_path):
        import gzip
        import unittest.mock as mock

        import fsspec
        import polars as pl

        from heldtospec.output.s3 import S3Output

        real_fs = fsspec.filesystem("file")  # captured before patching

        class Redirect:
            def open(self, path, mode, **kwargs):
                local = tmp_path / path.replace("s3://", "").replace("/", "_")
                return real_fs.open(str(local), mode, **kwargs)

        class Result:
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            metadata = {}
            passed = True
            violations = []

        with mock.patch.object(fsspec, "filesystem", lambda *a, **k: Redirect()):
            S3Output().write(
                Result(), {"path": "s3://bucket/out.json", "compression": "gzip"}
            )

        written = list(tmp_path.iterdir())
        assert len(written) == 1, written
        assert written[0].name == "bucket_out.json"
        raw = written[0].read_bytes()
        assert raw[:2] == bytes([0x1F, 0x8B]), raw[:8]
        assert b'"metric"' in gzip.decompress(raw)

    def test_an_unsupported_compression_value_fails_loudly(self, tmp_path):
        import unittest.mock as mock

        import fsspec
        import polars as pl
        import pytest

        from heldtospec.output.s3 import S3Output

        real_fs = fsspec.filesystem("file")

        class Redirect:
            def open(self, path, mode, **kwargs):
                local = tmp_path / path.replace("s3://", "").replace("/", "_")
                return real_fs.open(str(local), mode, **kwargs)

        class Result:
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            metadata = {}
            passed = True
            violations = []

        with mock.patch.object(fsspec, "filesystem", lambda *a, **k: Redirect()):
            with pytest.raises(ValueError, match="Compression type gz not supported"):
                S3Output().write(
                    Result(), {"path": "s3://bucket/o.json", "compression": "gz"}
                )


class TestThePathMustBeAnS3Uri:
    """The guard is a disjunction and only its empty half was covered.

    A path that is set but not an S3 URI -- a local file, an https link, a
    bucket name written without the scheme -- is the likelier mistake of the
    two, and it is the case where an `and` sails past the guard. What follows
    is `fsspec.filesystem("s3")` being handed a local path, which fails
    somewhere inside s3fs with a message about the wrong thing entirely.
    """

    @staticmethod
    def _result():
        class Result:
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            metadata = {}
            passed = True
            violations = []

        return Result()

    @pytest.mark.parametrize(
        "path",
        ["/tmp/out.json", "out.json", "https://example.com/o.json", "bucket/key"],
        ids=["absolute local", "relative local", "https", "no scheme"],
    )
    def test_a_path_that_is_not_s3_is_refused(self, path: str):
        with pytest.raises(ValueError, match="starting with s3://"):
            S3Output().write(self._result(), {"path": path})

    @pytest.mark.parametrize("path", [None, ""], ids=["absent", "empty"])
    def test_a_missing_path_is_refused_the_same_way(self, path):
        with pytest.raises(ValueError, match="starting with s3://"):
            S3Output().write(self._result(), {"path": path})

    def test_an_s3_uri_is_accepted(self, mock_fs):
        """Non-vacuity: inverting the guard rejects every valid path."""
        S3Output().write(self._result(), {"path": "s3://bucket/key.json"})

        assert mock_fs.open.called


class TestAnUnwritableFormatSaysWhichKindOfProblemItIs:
    """`parquet` is unimplemented; anything else is a mistake.

    Two different messages for two different situations, and the branch
    telling them apart was free. "Not yet implemented" tells a reader to ask
    for it or pick another format; "unsupported" tells them they made a typo.
    Collapsing the two sends each reader down the other one's path.
    """

    @staticmethod
    def _result():
        class Result:
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})
            metadata = {}
            passed = True
            violations = []

        return Result()

    def test_parquet_is_declared_unimplemented(self, mock_fs):
        with pytest.raises(NotImplementedError, match="not yet implemented"):
            S3Output().write(
                self._result(), {"path": "s3://b/k.parquet", "format": "parquet"}
            )

    @pytest.mark.parametrize("output_format", ["xml", "avro", "", "JSON"])
    def test_anything_else_is_an_unsupported_format(self, output_format: str, mock_fs):
        """Including `JSON` in the wrong case, which is a typo rather than a
        request for a feature."""
        with pytest.raises(ValueError, match="Unsupported format"):
            S3Output().write(
                self._result(), {"path": "s3://b/k", "format": output_format}
            )

    def test_the_two_messages_are_not_the_same(self, mock_fs):
        with pytest.raises(NotImplementedError) as unimplemented:
            S3Output().write(self._result(), {"path": "s3://b/k", "format": "parquet"})
        with pytest.raises(ValueError) as unsupported:
            S3Output().write(self._result(), {"path": "s3://b/k", "format": "xml"})

        assert str(unimplemented.value) != str(unsupported.value)

    @pytest.mark.parametrize("output_format", ["json", "csv"])
    def test_the_formats_that_do_work_still_do(self, output_format: str, mock_fs):
        """Non-vacuity for both classes above."""
        S3Output().write(self._result(), {"path": "s3://b/k", "format": output_format})

        assert mock_fs.open.called
