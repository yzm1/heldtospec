import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.ingest.core import load_source
from heldtospec.ingest.xml import _element_to_dict, read_xml

try:
    from lxml import etree
except ImportError:
    etree = None


@pytest.mark.skipif(etree is None, reason="lxml not installed")
def test_element_to_dict_structure():
    xml_str = """
    <root>
        <item id="1">
            <name>Item 1</name>
            <values>
                <val>10</val>
                <val>20</val>
            </values>
        </item>
        <item id="2">
            <name>Item 2</name>
        </item>
    </root>
    """
    root = etree.fromstring(xml_str)
    d = _element_to_dict(root)

    # Expected structure:
    # {
    #   "item": [
    #     {"id": "1", "name": "Item 1", "values": {"val": ["10", "20"]}},
    #     {"id": "2", "name": "Item 2"}
    #   ]
    # }
    # Note: <name>Item 1</name> has no attrs/children, so it becomes "Item 1"

    assert isinstance(d["item"], list)
    assert len(d["item"]) == 2
    assert d["item"][0]["id"] == "1"
    assert d["item"][0]["name"] == "Item 1"
    assert d["item"][0]["values"]["val"] == ["10", "20"]


@pytest.mark.skipif(etree is None, reason="lxml not installed")
def test_read_xml(tmp_path):
    xml_content = """
    <data>
        <row>
            <col1>A</col1>
            <col2>1</col2>
        </row>
        <row>
            <col1>B</col1>
            <col2>2</col2>
        </row>
    </data>
    """
    f = tmp_path / "test.xml"
    f.write_text(xml_content)

    lf = read_xml(str(f))
    df = lf.collect()

    # Structure: {"row": [{"col1": "A", "col2": "1"}, ...]}

    assert df.height == 1
    assert "row" in df.columns

    rows = df["row"][0]
    assert len(rows) == 2
    assert rows[0]["col1"] == "A"


@pytest.mark.skipif(etree is None, reason="lxml not installed")
def test_load_source_xml_with_datapath(tmp_path):
    xml_content = """
    <users>
        <user>
            <id>1</id>
            <name>Alice</name>
        </user>
        <user>
            <id>2</id>
            <name>Bob</name>
        </user>
    </users>
    """
    f = tmp_path / "users.xml"
    f.write_text(xml_content)

    source = FileSource(
        alias="users",
        path=str(f),
        data_path="user",  # Should explode the 'user' list
    )

    lf = load_source(source)
    df = lf.collect()

    # After data_path="user", we should have rows for each user
    assert df.height == 2
    assert "id" in df.columns
    assert "name" in df.columns

    # Check values
    assert df.filter(pl.col("name") == "Alice")["id"][0] == "1"
    assert df.filter(pl.col("name") == "Bob")["id"][0] == "2"


@pytest.mark.skipif(etree is None, reason="lxml not installed")
def test_read_xml_xpath(tmp_path):
    xml_content = """
    <root>
        <meta>
            <info>Ignore me</info>
        </meta>
        <data>
            <item id="1">A</item>
            <item id="2">B</item>
        </data>
    </root>
    """
    f = tmp_path / "xpath_test.xml"
    f.write_text(xml_content)

    # Select all 'item' elements
    lf = read_xml(str(f), xpath="//item")
    df = lf.collect()

    # Structure: [{"id": "1", "_text": "A"}, {"id": "2", "_text": "B"}]
    assert df.height == 2
    assert "id" in df.columns
    assert "_text" in df.columns
    assert df["_text"][0] == "A"


@pytest.mark.skipif(etree is None, reason="lxml not installed")
def test_load_source_xml_xpath_config(tmp_path):
    xml_content = """
    <catalog>
        <book id="bk101">
            <author>Gambardella, Matthew</author>
            <title>XML Developer's Guide</title>
            <price>44.95</price>
        </book>
        <book id="bk102">
            <author>Ralls, Kim</author>
            <title>Midnight Rain</title>
            <price>5.95</price>
        </book>
    </catalog>
    """
    f = tmp_path / "books.xml"
    f.write_text(xml_content)

    source = FileSource(alias="books", path=str(f), xpath="//book")

    lf = load_source(source)
    df = lf.collect()

    assert df.height == 2
    assert "author" in df.columns
    assert "title" in df.columns
    assert df.filter(pl.col("id") == "bk101")["price"][0] == "44.95"
