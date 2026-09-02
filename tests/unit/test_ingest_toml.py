import importlib.util
import sys

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.ingest.core import load_source
from heldtospec.ingest.toml import read_toml

# Skip tests if tomli is not installed on Python < 3.11
if sys.version_info < (3, 11):
    if importlib.util.find_spec("tomli") is None:
        pytest.skip("tomli not installed", allow_module_level=True)


def test_read_toml_basic(tmp_path):
    toml_content = """
    title = "TOML Example"

    [owner]
    name = "Tom Preston-Werner"
    dob = 1979-05-27T07:32:00-08:00
    """
    f = tmp_path / "example.toml"
    f.write_text(toml_content)

    lf = read_toml(str(f))
    df = lf.collect()

    assert df.height == 1
    assert df["title"][0] == "TOML Example"
    # Nested table becomes a struct or dict
    assert df["owner"][0]["name"] == "Tom Preston-Werner"


def test_read_toml_array_of_tables(tmp_path):
    toml_content = """
    [[products]]
    name = "Hammer"
    sku = 738592098

    [[products]]
    name = "Nail"
    sku = 284758393
    """
    f = tmp_path / "products.toml"
    f.write_text(toml_content)

    # By default, read_toml returns the root object.
    # So we expect a column "products" which is a list of structs.
    lf = read_toml(str(f))
    df = lf.collect()

    assert df.height == 1
    assert "products" in df.columns
    products = df["products"][0]
    assert len(products) == 2
    assert products[0]["name"] == "Hammer"


def test_load_source_toml_with_datapath(tmp_path):
    toml_content = """
    [[servers]]
    ip = "10.0.0.1"
    role = "frontend"

    [[servers]]
    ip = "10.0.0.2"
    role = "backend"
    """
    f = tmp_path / "servers.toml"
    f.write_text(toml_content)

    source = FileSource(
        alias="servers",
        path=str(f),
        data_path="servers",  # Should explode the 'servers' list
    )

    lf = load_source(source)
    df = lf.collect()

    assert df.height == 2
    assert "ip" in df.columns
    assert "role" in df.columns
    assert df.filter(pl.col("role") == "backend")["ip"][0] == "10.0.0.2"
