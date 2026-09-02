"""`.db` auto-detection was registered and then silently replaced.

`register_loader` overwrote entries without a word, so which loader served an
extension depended on import order. `duckdb.register_db_loader_with_detection`
claims `.db` to tell SQLite and DuckDB apart by magic bytes; `sqlite.py` also
claimed `.db` and, being imported second, replaced it. Every DuckDB `.db` file
was handed to the SQLite reader.

Chasing that surfaced a second bug the first one hid: `_is_duckdb_file` looked
for `DUCK` at offset 0, but DuckDB writes an 8-byte checksum first --

    b"\\x06\\xd7o'\\xc2\\xda\\xb3\\xb9DUCK@\\x00..."
                              ^^^^ offset 8

so every DuckDB file was reported "Unknown database file format". The detector
was never called, so nothing revealed that it could not detect.
"""

import ast
import pathlib
import sqlite3

import pytest

from heldtospec.config import FileSource
from heldtospec.ingest.core import load_source


@pytest.fixture
def duck_db(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    path = tmp_path / "real_duck.db"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE t AS SELECT 1 AS id, 'alice' AS name")
    con.close()
    return path


@pytest.fixture
def sqlite_db(tmp_path):
    path = tmp_path / "real_lite.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (id INTEGER, name TEXT)")
    con.execute("INSERT INTO t VALUES (2, 'bob')")
    con.commit()
    con.close()
    return path


class TestDuckDbMagicBytes:
    def test_a_real_duckdb_file_is_detected(self, duck_db):
        from heldtospec.ingest.duckdb import _is_duckdb_file

        assert _is_duckdb_file(str(duck_db)) is True

    def test_the_magic_really_is_at_offset_eight(self, duck_db):
        """Pinning the layout the fix depends on."""
        header = duck_db.read_bytes()[:16]
        assert header[8:12] == b"DUCK", header

    def test_a_real_sqlite_file_is_not_duckdb(self, sqlite_db):
        from heldtospec.ingest.duckdb import _is_duckdb_file

        assert _is_duckdb_file(str(sqlite_db)) is False

    def test_something_else_entirely_is_still_refused(self, tmp_path):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.duckdb import _is_duckdb_file

        path = tmp_path / "not_a_db.db"
        path.write_bytes(b"just some bytes that are not a database at all")
        with pytest.raises(DataIngestError, match="Unknown database file format"):
            _is_duckdb_file(str(path))


class TestTheDbExtensionResolvesToTheDetector:
    def test_db_is_served_by_the_auto_detector(self):
        import heldtospec.ingest.plugins  # noqa: F401 - forces registration
        from heldtospec.ingest.loaders import get_loader

        loader = get_loader(".db")
        assert loader is not None
        assert "read_db_auto_detect" in loader.__qualname__, loader.__qualname__

    def test_sqlite_keeps_its_own_extensions(self):
        import heldtospec.ingest.plugins  # noqa: F401
        from heldtospec.ingest.loaders import get_loader
        from heldtospec.ingest.sqlite import read_sqlite

        for ext in (".sqlite", ".sqlite3"):
            assert get_loader(ext) is read_sqlite, ext

    def test_a_duckdb_file_loads_through_db(self, duck_db):
        import heldtospec.ingest.plugins  # noqa: F401
        from heldtospec.ingest.loaders import get_loader

        rows = get_loader(".db")(str(duck_db), table="t").collect().to_dicts()
        assert rows == [{"id": 1, "name": "alice"}]

    def test_a_sqlite_file_still_loads_through_db(self, sqlite_db):
        """The guard: handing `.db` to the detector must not break SQLite."""
        import heldtospec.ingest.plugins  # noqa: F401
        from heldtospec.ingest.loaders import get_loader

        rows = get_loader(".db")(str(sqlite_db), table="t").collect().to_dicts()
        assert rows == [{"id": 2, "name": "bob"}]

    def test_a_duckdb_file_loads_through_the_public_source_router(self, duck_db):
        rows = (
            load_source(FileSource(alias="duck", path=str(duck_db), table="t"))
            .collect()
            .to_dicts()
        )
        assert rows == [{"id": 1, "name": "alice"}]

    def test_a_sqlite_file_loads_through_the_public_source_router(self, sqlite_db):
        rows = (
            load_source(FileSource(alias="sqlite", path=str(sqlite_db), table="t"))
            .collect()
            .to_dicts()
        )
        assert rows == [{"id": 2, "name": "bob"}]


class TestRegistrationIsNotSilentlyDuplicated:
    def test_replacing_a_loader_requires_explicit_override(self, caplog):
        import pytest

        from heldtospec.errors import PluginRegistrationError
        from heldtospec.ingest.loaders import _LOADER_REGISTRY, register_loader

        original = _LOADER_REGISTRY.get(".csv")
        try:
            with pytest.raises(PluginRegistrationError, match="override=True"):

                @register_loader([".csv"])
                def _rejected(path, columns=None):  # pragma: no cover - never run
                    raise AssertionError

            with caplog.at_level("WARNING"):

                @register_loader([".csv"], override=True)
                def _impostor(path, columns=None):  # pragma: no cover - never run
                    raise AssertionError
        finally:
            if original is not None:
                _LOADER_REGISTRY[".csv"] = original
        assert "Explicitly replacing loader" in caplog.text

    def test_registering_the_same_function_again_is_silent(self, caplog):
        from heldtospec.ingest.loaders import _LOADER_REGISTRY, register_loader

        existing = _LOADER_REGISTRY[".csv"]
        with caplog.at_level("WARNING"):
            register_loader([".csv"])(existing)
        assert "is being replaced" not in caplog.text

    def test_no_extension_is_claimed_by_two_module_level_loaders(self):
        """`loaders.py` carried shadowed copies of `read_csv` and
        `read_parquet` that lost the race to their dedicated modules - and the
        losers still pruned columns before core read the schema (finding 375),
        so an import-order change would have reintroduced cache poisoning."""
        claims: dict[str, list[str]] = {}
        for path in sorted(pathlib.Path("src/heldtospec/ingest").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and getattr(dec.func, "id", "") == "register_loader"
                    ):
                        for arg in dec.args:
                            if isinstance(arg, ast.List):
                                for element in arg.elts:
                                    claims.setdefault(element.value, []).append(
                                        f"{path.name}:{node.name}"
                                    )
        duplicates = {ext: who for ext, who in claims.items() if len(who) > 1}
        assert not duplicates, f"extensions registered more than once: {duplicates}"

    def test_loaders_py_no_longer_defines_the_shadowed_copies(self):
        tree = ast.parse(
            pathlib.Path("src/heldtospec/ingest/loaders.py").read_text(encoding="utf-8")
        )
        names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        assert "read_csv" not in names
        assert "read_parquet" not in names
