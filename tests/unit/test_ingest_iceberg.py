import os
import tempfile
from pathlib import Path

import polars as pl
import pytest

from heldtospec.errors import DataIngestError
from heldtospec.ingest.iceberg import read_iceberg

# The reason has to name what is actually missing. It said "pyiceberg not
# installed" while pyiceberg was installed and importable - `heldtospec doctor`
# reported it present in the same environment where this test skipped. What is
# missing is `sqlalchemy`, which `pyiceberg.catalog.sql` needs and which arrives
# with pyiceberg's own `sql-sqlite` extra. A contributor reading the old reason
# installed a package that was already there and saw the test skip again.
#
# It is a fixture dependency, not a runtime one: `heldtospec.ingest.iceberg` imports
# `pyiceberg` alone, so `heldtospec[iceberg]` reads Iceberg tables without it. Only
# authoring the table under test needs a SQL catalog.
try:
    import pyarrow as pa
    from pyiceberg.catalog.sql import SqlCatalog
    from pyiceberg.schema import Schema
    from pyiceberg.types import IntegerType, NestedField, StringType

    _MISSING = ""
except ImportError as exc:  # pragma: no cover - depends on the environment
    SqlCatalog = None
    _MISSING = exc.name or "a pyiceberg dependency"


@pytest.mark.skipif(
    SqlCatalog is None,
    reason=(
        f"iceberg fixtures need '{_MISSING}' "
        "(pip install 'pyiceberg[sql-sqlite]'); pyiceberg itself is not enough"
    ),
)
def test_read_iceberg():
    # Setup catalog
    warehouse_path = tempfile.mkdtemp()
    catalog_name = "test_catalog"
    # Use absolute path for sqlite db
    db_path = os.path.join(warehouse_path, "catalog.db")
    catalog = SqlCatalog(
        catalog_name,
        **{
            "uri": f"sqlite:///{db_path}",
            # On Windows this is file://C:\..., with the drive where a URI's
            # host goes. pyiceberg cannot open the well-formed file:///C:/...,
            # so this is the location a real Windows catalog records.
            "warehouse": f"file://{warehouse_path}",
        },
    )

    # Create table
    schema = Schema(
        NestedField(1, "id", IntegerType(), required=True),
        NestedField(2, "data", StringType(), required=False),
    )
    table_name = "default.my_table"
    try:
        catalog.create_namespace("default")
        table = catalog.create_table(table_name, schema=schema)

        # Append data using PyArrow
        df = pa.Table.from_pydict({"id": [1, 2], "data": ["a", "b"]})

        # Cast to match schema (id: int32 required, data: string optional)
        pa_schema = pa.schema(
            [
                pa.field("id", pa.int32(), nullable=False),
                pa.field("data", pa.string(), nullable=True),
            ]
        )
        df = df.cast(pa_schema)

        table.append(df)

        # Get table location
        # table_location = table.location()
        # Use metadata location directly as Polars seems to prefer it or needs version-hint otherwise
        metadata_location = table.metadata_location

        # Ensure it starts with file:// for local paths if pyiceberg returns that
        if not metadata_location.startswith(
            "file://"
        ) and not metadata_location.startswith("s3://"):
            metadata_location = Path(metadata_location).as_uri()

        # Polars scan_iceberg should handle this
        lf = read_iceberg(metadata_location)
        assert isinstance(lf, pl.LazyFrame)
        res = lf.collect()
        assert res.shape == (2, 2)
        assert res["id"][0] == 1

    finally:
        # Dispose the catalog's SQLAlchemy engine before removing the warehouse.
        # Without it the SQLite connections behind it are collected whenever the
        # garbage collector next runs, and pytest reports
        # `ResourceWarning: unclosed database` against whichever unrelated test
        # is executing at that moment. This test passes in isolation either way,
        # which is why enabling it broke a different file.
        import shutil

        catalog.engine.dispose()
        shutil.rmtree(warehouse_path)


def test_read_iceberg_not_found():
    # scan_iceberg is lazy and might not check existence until collect.
    # So we expect the underlying error (FileNotFoundError) during collect,
    # OR DataIngestError if it fails eagerly.
    # `Exception` was in this tuple, which made the other two decorative: the
    # assertion was "something was raised". It raises `DataIngestError`.
    with pytest.raises(DataIngestError):
        read_iceberg("non_existent_iceberg_path").collect()


def test_a_drive_in_the_host_position_is_read_as_a_local_path():
    """pyiceberg on Windows records `file://C:\\wh/default/t`; the eager
    existence check must look at `C:\\wh/default/t`, not `/default/t`."""
    from urllib.parse import urlparse

    from heldtospec.ingest.iceberg import _local_path

    parsed = urlparse("file://C:\\wh/default/my%20t")
    assert _local_path(parsed) == "C:\\wh/default/my t"
