import os
import tempfile

import fastavro
import polars as pl
import pytest

from quivra.ingest.avro import read_avro
from quivra.errors import DataIngestError


@pytest.fixture
def avro_file():
    schema = {
        "doc": "A weather reading.",
        "name": "Weather",
        "namespace": "test",
        "type": "record",
        "fields": [
            {"name": "station", "type": "string"},
            {"name": "time", "type": "long"},
            {"name": "temp", "type": "int"},
        ],
    }
    records = [
        {"station": "011990-99999", "time": -619524000000, "temp": 0},
        {"station": "011990-99999", "time": -619506000000, "temp": 22},
    ]
    
    with tempfile.NamedTemporaryFile(suffix=".avro", delete=False) as tmp:
        fastavro.writer(tmp, schema, records)
        tmp_path = tmp.name
        
    yield tmp_path
    os.remove(tmp_path)


def test_read_avro(avro_file):
    lf = read_avro(avro_file)
    assert isinstance(lf, pl.LazyFrame)
    df = lf.collect()
    assert df.shape == (2, 3)
    assert df["station"][0] == "011990-99999"
    assert df["temp"][1] == 22


def test_read_avro_not_found():
    with pytest.raises(DataIngestError):
        read_avro("non_existent.avro")
