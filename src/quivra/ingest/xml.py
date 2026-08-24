from functools import lru_cache
from typing import Any

import fsspec
import polars as pl

from ..errors import DataIngestError
from ..resources import ManagedFsspecFile
from .cache import CACHE_SIZE
from .loaders import register_loader

try:
    from lxml import etree
except ImportError:
    etree = None


def _element_to_dict(elem: Any) -> dict[str, Any] | str:
    """
    Recursively converts an lxml Element to a dictionary.
    Handles attributes, text content, and children.
    """
    # Start with attributes
    d: dict[str, Any] = dict(elem.attrib)

    # Handle text content
    text = elem.text
    if text and text.strip():
        # If there are no attributes and no children, return the text directly?
        # No, because we might be in a list of elements where some have attrs/children and some don't.
        # Consistency is key. Let's use a special key for text if there are other fields.
        if not d and len(elem) == 0:
            return str(text).strip()
        d["_text"] = str(text).strip()

    # Handle children
    children = list(elem)
    if children:
        # Count occurrences of each tag to decide between list or single item
        tag_counts: dict[str, int] = {}
        # lxml gives comments and processing instructions a *callable* `.tag`
        # (`etree.Comment`, `etree.PI`) rather than a string. They were counted
        # and then used as dict keys, so an ordinary comment inside a data
        # element reached polars as a column name and failed the load with a
        # message naming no XML concept at all:
        #
        #   <root><row><!-- a comment --><name>alice</name></row></root>
        #   -> DataIngestError: 'cython_function_or_method' object is not an
        #      instance of 'str'
        children = [child for child in children if isinstance(child.tag, str)]
        if not children:
            return d

        for child in children:
            tag = child.tag
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

        for child in children:
            tag = child.tag
            child_val = _element_to_dict(child)

            if tag_counts[tag] > 1:
                # It's a list
                if tag not in d:
                    d[tag] = []
                if not isinstance(d[tag], list):
                    # Should not happen if logic is correct, but for safety
                    d[tag] = [d[tag]]
                d[tag].append(child_val)
            else:
                # Single item
                d[tag] = child_val

    return d


@register_loader([".xml"])
@lru_cache(maxsize=CACHE_SIZE)
def read_xml(path: str, xpath: str | None = None) -> pl.LazyFrame:
    """
    Reads an XML file into a Polars LazyFrame.
    Converts the XML tree into a nested dictionary structure.

    Args:
        path: Path to the XML file.
        xpath: Optional XPath expression to select elements.
    """
    if etree is None:
        raise ImportError(
            "lxml is required for XML support. Install with 'pip install quivra[xml]'"
        )

    try:
        with ManagedFsspecFile(path, "rb") as f:
            tree = etree.parse(f)

        if xpath:
            elements = tree.xpath(xpath)
            data = []
            for el in elements:
                if hasattr(el, "tag"):
                    data.append(_element_to_dict(el))
                else:
                    # Primitive value (string, number, bool)
                    data.append({"value": str(el)})

            if not data:
                return pl.DataFrame([]).lazy()

            df = pl.DataFrame(data)
        else:
            root = tree.getroot()
            data_dict = _element_to_dict(root)

            if isinstance(data_dict, dict):
                df = pl.DataFrame([data_dict])
            elif isinstance(data_dict, list):
                df = pl.DataFrame(data_dict)
            else:
                df = pl.DataFrame([{"value": data_dict}])

        return df.lazy()

    except Exception as e:
        raise DataIngestError(f"Error reading XML file '{path}': {e}") from e
