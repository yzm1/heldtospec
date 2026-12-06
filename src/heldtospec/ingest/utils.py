import json
import pathlib
import re
from difflib import get_close_matches
from typing import Any, cast

import polars as pl

from ..errors import DataIngestError
from ..log import logger


def _suggest_similar_files(
    missing_path: pathlib.Path, search_depth: int = 2
) -> list[str]:
    """Find similar files in parent directories to suggest alternatives.

    Args:
        missing_path: The path that was not found
        search_depth: How many parent directories to search (default: 2)

    Returns:
        List of similar file paths (up to 3 matches)
    """
    # Get all files in the parent directory and subdirectories
    similar_files = []
    try:
        if not missing_path.parent.exists():
            return []
        parent = missing_path.parent
        # Search current directory and up to search_depth parent directories
        for depth in range(search_depth + 1):
            search_dir = parent
            for _ in range(depth):
                if search_dir.parent == search_dir:  # Reached root
                    break
                search_dir = search_dir.parent

            if not search_dir.exists():
                continue

            # Get all files with similar extensions
            target_ext = missing_path.suffix.lower()
            candidates = []
            for item in search_dir.rglob(f"*{target_ext}" if target_ext else "*"):
                if item.is_file():
                    candidates.append(str(item))

            # Find close matches to the full path
            matches = get_close_matches(str(missing_path), candidates, n=3, cutoff=0.6)
            similar_files.extend(matches)

            if similar_files:
                break  # Stop searching if we found matches

    except (PermissionError, OSError):
        pass  # Silently fail if we can't search

    return similar_files[:3]  # Return up to 3 suggestions


#: A name safe to paste into SQL without dialect-specific quoting. Tables may
#: be schema-qualified with a single dot; columns may not, since they are
#: selected from a subquery alias.
_PLAIN_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_QUALIFIED_IDENTIFIER = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$"
)


def validate_sql_identifiers(
    names: list[str], *, kind: str = "column", allow_qualified: bool = False
) -> None:
    """Refuse names that cannot be interpolated into SQL safely.

    `table`, and the `cols` list, come from user config and were pasted into
    SQL unquoted:

        SELECT * FROM t"; DROP TABLE users; --
        SELECT id, x"; DROP TABLE users; -- FROM (SELECT * FROM t) AS _heldtospec_sub

    Quoting correctly needs dialect awareness - `ingest/db.py` supports nine
    schemes and MySQL disagrees with the rest about quoted identifiers - so the
    safe answer is to refuse anything that is not a plain identifier. A name
    needing spaces or punctuation can be used inside `query`, which the user
    writes deliberately and which is a SQL fragment by design.
    """
    pattern = _QUALIFIED_IDENTIFIER if allow_qualified else _PLAIN_IDENTIFIER
    unsafe = [n for n in names if not pattern.match(n)]
    if unsafe:
        shape = (
            "letters, digits and underscores, optionally schema-qualified "
            "with a single dot"
            if allow_qualified
            else "letters, digits and underscores, not starting with a digit"
        )
        raise DataIngestError(
            f"{kind.capitalize()} name(s) cannot be used in a database query: "
            f"{', '.join(repr(n) for n in unsafe)}. Names must be plain "
            f"identifiers ({shape}). Use the `query` option for anything else."
        )


def _validate_column_names(columns: list[str], file_alias: str) -> None:
    """Validate column names for duplicates and problematic characters.

    Args:
        columns: List of column names to validate
        file_alias: Alias of the file for error reporting

    Raises:
        DataIngestError: If duplicate columns or invalid characters found
    """
    if not columns:
        return

    # Check for duplicates using Counter
    from collections import Counter

    col_counts = Counter(columns)
    duplicates = [col for col, count in col_counts.items() if count > 1]

    if duplicates:
        raise DataIngestError(
            f"File '{file_alias}' has duplicate column names: {duplicates}. "
            f"Column names must be unique."
        )

    # Check for problematic characters
    problematic = [
        col
        for col in columns
        if any(char in col for char in ["\n", "\r", "\t", "\0"]) or col != col.strip()
    ]

    if problematic:
        logger.warning(
            f"File '{file_alias}' has columns with problematic characters "
            f"or whitespace: {problematic}. This may cause issues."
        )


def detect_protocol(uri: str) -> str:
    """Detect the protocol from a URI.

    Args:
        uri: The URI to check (e.g. s3://bucket/key)

    Returns:
        The protocol scheme (e.g. s3, gs, az, http) or 'file' if none.
    """
    if "://" not in uri:
        return "file"

    scheme = uri.split("://", 1)[0].lower()

    # Normalize variants
    if scheme in ("gcs", "gs"):
        return "gs"
    if scheme in ("abfs", "az", "abfss"):
        return "az"

    return scheme


def analyze_protocol_error(uri: str, error: Exception) -> str | None:
    """Analyze an error related to a specific protocol and return a helpful hint.

    Args:
        uri: The URI that failed
        error: The exception caught

    Returns:
        A suggestion string or None if no specific advice is available.
    """
    protocol = detect_protocol(uri)
    msg = str(error).lower()

    if protocol == "s3":
        if "forbidden" in msg or "403" in msg or "access denied" in msg:
            return (
                "S3 Access Denied. Check AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY "
                "or ~/.aws/credentials. Verify IAM permissions."
            )
        # botocore renders the error *code* into the message, so the words
        # arrive unspaced: "An error occurred (NoSuchBucket) when calling the
        # ListObjectsV2 operation: The specified bucket does not exist". None
        # of "no such bucket", "404" or "not found" appears in that string, so
        # the commonest S3 misconfiguration reached no branch at all and the
        # user got the raw error with no hint. Matched by code as well as by
        # prose.
        if any(p in msg for p in ("no such bucket", "nosuchbucket", "nosuchkey")):
            return "S3 Bucket or Key not found. Check the URI and AWS_DEFAULT_REGION."
        if "404" in msg:
            return "S3 Bucket or Key not found. Check the URI and AWS_DEFAULT_REGION."
        # `InvalidAccessKeyId` and `SignatureDoesNotMatch` are credential
        # failures that say neither "missing" nor "credential"; both used to
        # fall through to no hint.
        if ("missing" in msg and "credential" in msg) or any(
            p in msg for p in ("invalidaccesskeyid", "signaturedoesnotmatch")
        ):
            return (
                "Missing or invalid AWS credentials. Check "
                "AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY."
            )
        if "module" in msg or "import" in msg or "not found" in msg:
            return "Missing S3 dependencies. Run: pip install heldtospec[s3]"

    elif protocol == "gs":
        if "forbidden" in msg or "403" in msg:
            return (
                "GCS Access Denied. Check GOOGLE_APPLICATION_CREDENTIALS "
                "points to a valid JSON key file."
            )
        if "module" in msg or "import" in msg:
            return "Missing GCS dependencies. Run: pip install heldtospec[gcs]"

    elif protocol == "az":
        if "authorization" in msg or "403" in msg:
            return (
                "Azure Authorization Failed. Check AZURE_STORAGE_CONNECTION_STRING "
                "or Account Name/Key."
            )
        if "module" in msg or "import" in msg:
            return "Missing Azure dependencies. Run: pip install heldtospec[azure]"

    elif protocol in ("http", "https"):
        if "403" in msg:
            return "HTTP 403 Forbidden. The resource may require authentication."
        if "404" in msg:
            return "HTTP 404 Not Found. Check the URL."

    return None


def _apply_data_path(lf: pl.LazyFrame, data_path: str) -> pl.LazyFrame:
    """Navigates nested data structure in a LazyFrame based on a dot-path."""
    # Schema check requires collect_schema()
    try:
        schema = lf.collect_schema()
        if not schema:
            logger.warning("Cannot apply data_path to empty DataFrame (no columns).")
            return lf
    except Exception as e:
        logger.warning(f"Could not collect schema for data_path application: {e}")
        return lf

    logger.debug(
        f"Applying data_path: '{data_path}' to LazyFrame with schema: {schema}"
    )
    current_expr: pl.Expr = pl.struct(pl.all())

    path_parts = data_path.split(".")
    try:
        for part in path_parts:
            current_expr = current_expr.struct.field(part)

        final_col_name = path_parts[-1]

        lf_nested = lf.select(current_expr.alias(final_col_name))

        nested_schema = lf_nested.collect_schema()

        if final_col_name not in nested_schema.names():
            # Same reasoning as the except branch below: a data_path that does
            # not resolve must stop the load, not quietly hand back the
            # un-navigated frame.
            raise DataIngestError(
                f"Data path '{data_path}' did not resolve to a column "
                f"('{final_col_name}' is missing after navigation). "
                f"Top-level columns available: {', '.join(schema.names())}"
            )

        lf_result = lf_nested
        final_col_type = nested_schema[final_col_name]

        # Handle List of Structs
        if isinstance(final_col_type, pl.List) and isinstance(
            final_col_type.inner, pl.Struct
        ):
            logger.debug(
                f"Exploding list of structs in column '{final_col_name}' from data_path."
            )
            # Preserve Polars' pre-2.0 empty-list behavior explicitly.  We
            # remove the resulting null rows immediately below, so changing
            # this default would be both noisy now and semantically risky on
            # a future Polars upgrade.
            lf_exploded = lf_result.explode(final_col_name, empty_as_null=True)
            # Drop nulls that resulted from empty lists (Polars explode behavior)
            lf_exploded = lf_exploded.drop_nulls(subset=[final_col_name])

            exploded_schema = lf_exploded.collect_schema()

            # Check if the column still exists and is a struct after exploding
            if final_col_name in exploded_schema.names() and isinstance(
                exploded_schema[final_col_name], pl.Struct
            ):
                struct_type = cast(pl.Struct, exploded_schema[final_col_name])
                if struct_type.fields:  # Check if struct is not empty
                    lf_result = lf_exploded.unnest(final_col_name)
                else:  # Drop empty struct column
                    lf_result = lf_exploded.drop(final_col_name)
            else:
                # If column is gone or not a struct after explode (e.g., all nulls exploded)
                lf_result = lf_exploded

        # Handle single Struct
        elif isinstance(final_col_type, pl.Struct):
            logger.debug(f"Column '{final_col_name}' is a struct. Unnesting.")
            if final_col_type.fields:  # Check if struct is not empty
                lf_result = lf_result.unnest(final_col_name)
            else:  # Drop empty struct column
                lf_result = lf_result.drop(final_col_name)

        return lf_result

    except Exception as e:
        # Returning the original frame meant a typo'd path silently changed
        # what was being checked, rather than stopping:
        #
        #   correct data_path  -> (0, {('row_count', 'id'): 3})
        #   typo'd data_path   -> (0, {('row_count', 'results'): 1})
        #
        # Three rows of items became one row of the raw wrapper, every metric
        # measured something else entirely, and the run still exited 0. The
        # error was logged, which is no help to CI reading an exit code.
        available = ", ".join(schema.names()) if schema else "none"
        raise DataIngestError(
            f"Could not apply data_path '{data_path}': {e}. "
            f"Top-level columns available: {available}"
        ) from e


def _safe_json_loads(json_string: str | None) -> dict[str, Any] | None:
    """Safely parse a JSON string, returning dict on success, None on error."""
    if json_string is None:
        return None
    try:
        loaded = json.loads(json_string)
        return loaded if isinstance(loaded, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


def _is_remote_path(path_str: str) -> bool:
    """Checks if the path is a remote URL (s3://, http://, https://)."""
    return path_str.startswith(("s3://", "http://", "https://", "gs://", "abfs://"))


def _is_glob_pattern(path_str: str) -> bool:
    """Detect if the path string contains glob wildcards (*, ?, [])."""
    # Simple heuristic for glob patterns
    return any(char in path_str for char in ["*", "?", "[", "]"])


def _get_extension(path_str: str) -> str:
    """Extracts the file extension from a path, handling URL query parameters."""
    # Remove query parameters if present
    clean_path = path_str.split("?")[0]
    return pathlib.Path(clean_path).suffix.lower()
