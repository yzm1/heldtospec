import json
from dataclasses import dataclass, field
from typing import Any

from heldtospec.log import logger

# The key GX writes a suite's name under. The fallback is deliberately visible
# (see `parse_dict`) rather than silently naming every unrecognised suite the
# same thing - the suite name becomes the analysis task's name in the migrated
# config, so "unknown_suite" is what the user would then see in every report.
SUITE_NAME_KEY = "expectation_suite_name"
UNKNOWN_SUITE = "unknown_suite"


@dataclass
class GXExpectation:
    """Represents a single Great Expectations expectation."""

    type: str
    kwargs: dict[str, Any]
    meta: dict[str, Any]


@dataclass
class GXSuite:
    """Represents a parsed Great Expectations suite.

    ``skipped`` holds entries that were in the file but could not be read as
    expectations - no ``expectation_type``, or not an object at all. They are
    kept rather than discarded because the migration reports a success rate,
    and a denominator that quietly excludes whatever failed is not a rate.
    """

    name: str
    expectations: list[GXExpectation]
    meta: dict[str, Any]
    skipped: list[str] = field(default_factory=list)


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
            GXParserError: If the file cannot be read, is not valid JSON, or is
                not shaped like a GX suite.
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

        try:
            return self.parse_dict(data)
        except GXParserError as e:
            # Name the file. Without it the CLI reported, verbatim:
            #     GX Migration failed: 'str' object has no attribute 'get'
            raise GXParserError(f"{path}: {e}") from e

    def parse_dict(self, data: dict[str, Any]) -> GXSuite:
        """
        Parse a dictionary representation of a GX suite.

        Args:
            data: Dictionary containing the suite data.

        Returns:
            GXSuite object. Entries that are not readable as expectations are
            recorded in ``GXSuite.skipped`` and warned about, not dropped.

        Raises:
            GXParserError: If `data` is not shaped like a GX suite.
        """
        # These shapes used to escape as TypeError and AttributeError, against a
        # docstring promising GXParserError - seven of ten hostile inputs did.
        if not isinstance(data, dict):
            raise GXParserError(
                f"Expected a GX suite object, got {type(data).__name__}."
            )

        name = data.get(SUITE_NAME_KEY)
        if not name:
            logger.warning(
                "No '%s' in the suite; naming it '%s'. This becomes the "
                "analysis task's name in the migrated config.",
                SUITE_NAME_KEY,
                UNKNOWN_SUITE,
            )
            name = UNKNOWN_SUITE

        expectations_data = data.get("expectations", [])
        if expectations_data is None:
            expectations_data = []
        if not isinstance(expectations_data, list):
            raise GXParserError(
                f"'expectations' must be a list, got "
                f"{type(expectations_data).__name__}."
            )

        meta = data.get("meta") or {}
        if not isinstance(meta, dict):
            logger.warning(
                "Suite 'meta' is a %s, not an object; ignoring it.",
                type(meta).__name__,
            )
            meta = {}

        expectations = []
        skipped: list[str] = []
        for index, exp in enumerate(expectations_data):
            # Skipped entries used to `continue` in silence. Combined with the
            # migration's success rate that was actively misleading: a suite of
            # three expectations, two of them malformed, reported
            #
            #     Supported Expectations     1
            #     Unsupported Expectations   0
            #     Success Rate           100.0%
            #
            # because the denominator only ever saw what the parser had let
            # through. They are now warned about and carried out of here.
            if not isinstance(exp, dict):
                reason = f"entry {index} is a {type(exp).__name__}, not an object"
                logger.warning("Skipping GX expectation: %s.", reason)
                skipped.append(reason)
                continue

            exp_type = exp.get("expectation_type")
            if not exp_type:
                reason = f"entry {index} has no 'expectation_type'"
                logger.warning("Skipping GX expectation: %s.", reason)
                skipped.append(reason)
                continue

            kwargs = exp.get("kwargs")
            if not isinstance(kwargs, dict):
                if kwargs is not None:
                    logger.warning(
                        "GX expectation '%s' has a %s for 'kwargs', not an "
                        "object; treating it as empty.",
                        exp_type,
                        type(kwargs).__name__,
                    )
                kwargs = {}

            exp_meta = exp.get("meta")
            if not isinstance(exp_meta, dict):
                exp_meta = {}

            expectations.append(
                GXExpectation(type=exp_type, kwargs=kwargs, meta=exp_meta)
            )

        return GXSuite(name=name, expectations=expectations, meta=meta, skipped=skipped)
