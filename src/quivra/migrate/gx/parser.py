import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class GXExpectation:
    """Represents a single Great Expectations expectation."""

    type: str
    kwargs: dict[str, Any]
    meta: dict[str, Any]


@dataclass
class GXSuite:
    """Represents a parsed Great Expectations suite."""

    name: str
    expectations: list[GXExpectation]
    meta: dict[str, Any]


class GXParserError(Exception):
    """Raised when parsing fails."""

    pass


class GXParser:
    """Parses Great Expectations JSON suite files."""

    def parse_file(self, path: str) -> GXSuite:
        """
        Parse a GX expectation suite JSON file.

        Args:
            path: Path to the JSON file.

        Returns:
            GXSuite object containing the parsed suite.

        Raises:
            GXParserError: If the file cannot be read or is invalid JSON.
        """
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError as e:
            raise GXParserError(f"File not found: {path}") from e
        except json.JSONDecodeError as e:
            raise GXParserError(f"Invalid JSON in {path}: {e}") from e
        except Exception as e:
            raise GXParserError(f"Error reading file {path}: {e}") from e

        return self.parse_dict(data)

    def parse_dict(self, data: dict[str, Any]) -> GXSuite:
        """
        Parse a dictionary representation of a GX suite.

        Args:
            data: Dictionary containing the suite data.

        Returns:
            GXSuite object.
        """
        name = data.get("expectation_suite_name", "unknown_suite")
        expectations_data = data.get("expectations", [])
        meta = data.get("meta", {})

        expectations = []
        for exp in expectations_data:
            exp_type = exp.get("expectation_type")
            if not exp_type:
                continue  # Skip malformed expectations

            kwargs = exp.get("kwargs", {})
            exp_meta = exp.get("meta", {})

            expectations.append(
                GXExpectation(type=exp_type, kwargs=kwargs, meta=exp_meta)
            )

        return GXSuite(name=name, expectations=expectations, meta=meta)
