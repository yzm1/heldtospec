"""Utility functions for text processing and LLM operations."""


def truncate_text(text: str, max_length: int = 1000, suffix: str = "...") -> str:
    """Truncate text to maximum length.

    Args:
        text: Input text
        max_length: Maximum character length
        suffix: Suffix to append to truncated text

    Returns:
        Truncated text
    """
    if len(text) <= max_length:
        return text
    # Ensure result is exactly max_length by reserving space for suffix
    return text[: max_length - len(suffix)] + suffix


def extract_json_from_markdown(text: str) -> str:
    """Extract JSON from markdown code blocks.

    Handles common LLM output format: ```json\\n{...}\\n```

    Args:
        text: Text potentially containing JSON in markdown

    Returns:
        Extracted JSON string or original text if no code block found
    """
    import re

    # Pattern for ```json ... ``` or ``` ... ```
    pattern = r"```(?:json)?\s*\n(.*?)\n```"
    match = re.search(pattern, text, re.DOTALL)

    if match:
        return match.group(1).strip()
    return text.strip()


def clean_llm_output(text: str) -> str:
    """Clean common LLM output artifacts.

    Args:
        text: Raw LLM output

    Returns:
        Cleaned text
    """
    text = text.strip()

    # Remove markdown code blocks if present
    text = extract_json_from_markdown(text)

    # Remove leading/trailing whitespace from each line
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)

    return text
