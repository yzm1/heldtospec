"""A comment inside a data element broke the XML loader.

lxml gives comments and processing instructions a *callable* `.tag`
(`etree.Comment`, `etree.PI`) rather than a string. `_element_to_dict` counted
them and then used them as dict keys, so they reached polars as column names:

    <root><row><!-- a comment --><name>alice</name></row></root>
    -> DataIngestError: 'cython_function_or_method' object is not an instance
       of 'str'

The message names no XML concept at all, and comments in XML are ordinary.
"""

import pytest

pytest.importorskip("lxml", reason="XML support is an optional extra")

from heldtospec.ingest.xml import read_xml  # noqa: E402


def _write(tmp_path, name, body):
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return str(path)


class TestNonElementNodesAreSkipped:
    def test_a_comment_inside_an_element(self, tmp_path):
        path = _write(
            tmp_path,
            "c.xml",
            "<root><row><!-- a comment --><name>alice</name></row></root>",
        )
        assert read_xml(path).collect().to_dicts() == [{"row": {"name": "alice"}}]

    def test_a_processing_instruction(self, tmp_path):
        path = _write(
            tmp_path,
            "pi.xml",
            "<root><row><?target instruction?><name>bob</name></row></root>",
        )
        assert read_xml(path).collect().to_dicts() == [{"row": {"name": "bob"}}]

    def test_an_element_containing_only_a_comment(self, tmp_path):
        path = _write(
            tmp_path, "only.xml", "<root><row><!-- nothing else --></row></root>"
        )
        assert read_xml(path).collect().to_dicts() == [{"row": {}}]

    def test_several_comments_do_not_become_a_repeated_tag(self, tmp_path):
        """Two same-'tag' nodes would otherwise be collected into a list."""
        path = _write(
            tmp_path,
            "two.xml",
            "<root><row><!-- one --><name>c</name><!-- two --></row></root>",
        )
        assert read_xml(path).collect().to_dicts() == [{"row": {"name": "c"}}]


class TestOrdinaryXmlIsUnaffected:
    """The guard: skipping non-element nodes must not drop real data."""

    def test_attributes_and_text(self, tmp_path):
        path = _write(tmp_path, "a.xml", '<root><row id="1">alice</row></root>')
        assert read_xml(path).collect().to_dicts() == [
            {"row": {"id": "1", "_text": "alice"}}
        ]

    def test_repeated_tags_still_become_a_list(self, tmp_path):
        path = _write(tmp_path, "r.xml", "<root><item>a</item><item>b</item></root>")
        assert read_xml(path).collect().to_dicts() == [{"item": ["a", "b"]}]

    def test_nested_elements_survive(self, tmp_path):
        path = _write(tmp_path, "n.xml", "<root><row><a><b>deep</b></a></row></root>")
        assert read_xml(path).collect().to_dicts() == [{"row": {"a": {"b": "deep"}}}]


class TestExternalEntitiesAreNotResolved:
    """Checked rather than assumed: lxml's default parser leaves the internal
    DTD subset unprocessed, so a classic XXE payload is not expanded."""

    def test_a_file_entity_is_not_expanded(self, tmp_path):
        secret = tmp_path / "secret.txt"
        secret.write_text("SECRET-CANARY-12345", encoding="utf-8")
        path = _write(
            tmp_path,
            "xxe.xml",
            '<?xml version="1.0"?>\n'
            f'<!DOCTYPE root [ <!ENTITY xxe SYSTEM "file://{secret}"> ]>\n'
            "<root><row><name>&xxe;</name></row></root>",
        )
        from heldtospec.errors import DataIngestError

        with pytest.raises(DataIngestError) as exc:
            read_xml(path).collect()
        assert "SECRET-CANARY-12345" not in str(exc.value)
