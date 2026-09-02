"""Tests for utility functions."""

from heldtospec_llm.utils import (
    clean_llm_output,
    extract_json_from_markdown,
    truncate_text,
)


def test_truncate_text():
    """Test text truncation."""
    text = "Hello, world! This is a long text."

    truncated = truncate_text(text, max_length=15)
    assert truncated == "Hello, world..."
    assert len(truncated) == 15


def test_truncate_text_no_truncation():
    """Test that short text is not truncated."""
    text = "Short"

    truncated = truncate_text(text, max_length=100)
    assert truncated == text


def test_extract_json_from_markdown():
    """Test JSON extraction from markdown code blocks."""
    markdown = """Here is the JSON:
```json
{"name": "Alice", "age": 30}
```
That's it!"""

    extracted = extract_json_from_markdown(markdown)
    assert extracted == '{"name": "Alice", "age": 30}'


def test_extract_json_from_markdown_no_language():
    """Test extraction from generic code blocks."""
    markdown = """```
{"name": "Bob"}
```"""

    extracted = extract_json_from_markdown(markdown)
    assert extracted == '{"name": "Bob"}'


def test_extract_json_no_markdown():
    """Test extraction when no markdown is present."""
    text = '{"name": "Charlie"}'

    extracted = extract_json_from_markdown(text)
    assert extracted == text


def test_clean_llm_output():
    """Test cleaning LLM output."""
    raw = """
```json
{"result": "success"}
```
  """

    cleaned = clean_llm_output(raw)
    assert cleaned == '{"result": "success"}'


def test_clean_llm_output_plain_text():
    """Test cleaning plain text output."""
    raw = "  Hello  \n  World  "

    cleaned = clean_llm_output(raw)
    assert cleaned == "Hello\nWorld"
