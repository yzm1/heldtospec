import os
import tempfile

import polars as pl
import pytest

from quivra.errors import DataIngestError
from quivra.ingest.iceberg import read_iceberg

try:
    import pyarrow as pa
    from pyiceberg.catalog.sql import SqlCatalog
    from pyiceberg.schema import Schema
    from pyiceberg.types import IntegerType, NestedField, StringType
except ImportError:
    SqlCatalog = None


@pytest.mark.skipif(SqlCatalog is None, reason="pyiceberg not installed")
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
            metadata_location = f"file://{metadata_location}"

        # Polars scan_iceberg should handle this
        lf = read_iceberg(metadata_location)
        assert isinstance(lf, pl.LazyFrame)
        res = lf.collect()
        assert res.shape == (2, 2)
        assert res["id"][0] == 1

    finally:
        # Cleanup
        import shutil

        shutil.rmtree(warehouse_path)


def test_read_iceberg_not_found():
    # scan_iceberg is lazy and might not check existence until collect.
    # So we expect the underlying error (FileNotFoundError) during collect,
    # OR DataIngestError if it fails eagerly.
    with pytest.raises((DataIngestError, FileNotFoundError, Exception)):
        read_iceberg("non_existent_iceberg_path").collect()
