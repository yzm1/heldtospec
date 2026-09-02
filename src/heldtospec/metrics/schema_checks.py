import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register

#: Spellings a config may reasonably use for a Polars dtype, mapped to the
#: lower-cased form of what `str(dtype)` produces. The table used to hold four
#: entries - string/int/float/bool - so the most natural Python spellings were
#: rejected as mismatches::
#:
#:     expected s='str'      -> 0.0  ['s: expected str, got String']
#:     expected i='i64'      -> 0.0  ['i: expected i64, got Int64']
#:
#: while 'string', 'int' and 'STRING' were accepted. Polars' own dtype names
#: (Int64, String, Float32, ...) always work and are not listed here; only the
#: aliases need naming.
TYPE_ALIASES = {
    # Python builtins
    "str": "string",
    "int": "int64",
    "float": "float64",
    "bool": "boolean",
    "bytes": "binary",
    # Polars' pre-1.0 name for the string type, still widely written
    "utf8": "string",
    # Rust-style widths, which Polars' own docs use
    "i8": "int8",
    "i16": "int16",
    "i32": "int32",
    "i64": "int64",
    "u8": "uint8",
    "u16": "uint16",
    "u32": "uint32",
    "u64": "uint64",
    "f32": "float32",
    "f64": "float64",
    # Common longhand
    "integer": "int64",
    "double": "float64",
    "text": "string",
    "datetime64": "datetime",
}


def _base_type(normalized: str) -> str:
    """The type name without its parameters: `datetime(time_unit='us')` -> `datetime`."""
    head, _, _ = normalized.partition("(")
    return head.strip()


def _types_match(expected_type_str: str, actual_type_str: str) -> bool:
    """Whether a declared type describes an actual Polars dtype.

    Comparison used to be equality of the two normalized strings, and a real
    column's dtype carries its parameters - `Datetime(time_unit='us',
    time_zone=None)`, `List(Int64)`, `Struct({'a': Int64})`. Nothing that writes
    a *generic* type name could ever match them, which broke the contract round
    trip: `heldtospec contract init` writes `type: datetime` from
    `infer.dtype_mapper.map_polars_dtype`, and `heldtospec contract verify` on the
    same file then reported `schema_match 0.0`.

    Four of fourteen real column types were affected - Datetime, Duration, List
    and Struct. Enum and Decimal passed only by accident, because
    `map_polars_dtype` falls through to `str(dtype).lower()` for them, which is
    exactly what this function compares against.

    A bare expected name matches any parameterisation of that type, which is the
    useful reading of `type: datetime`. An expected name that *does* carry
    parameters is still compared in full, so `datetime(time_unit='ns')` does not
    match a microsecond column - pinning the unit remains possible.
    """
    expected = _normalize_type(expected_type_str)
    actual = _normalize_type(actual_type_str)
    if expected == actual:
        return True
    if "(" not in expected:
        return expected == _base_type(actual)
    return False


def _normalize_type(type_str: str) -> str:
    """Normalize a type string for comparison.

    Case-insensitive, and resolves the aliases in `TYPE_ALIASES`. Anything
    else is compared as written against the lower-cased `str(dtype)`, so every
    Polars dtype name works without being listed.
    """
    normalized = type_str.strip().lower()
    return TYPE_ALIASES.get(normalized, normalized)


@register(
    parameters={
        "expected_schema": {
            "type": dict,
            "required": True,
            "description": (
                "Mapping of column name to expected type string, e.g. "
                '{"col1": "Int64", "col2": "String"}.'
            ),
        },
    },
)
class SchemaMatch:
    """Checks that the expected columns exist with the expected types.

    Returns 1.0 when every expected column is present with a matching type and
    0.0 otherwise, so **1.0 is the good outcome** and the rule is ``min: 1.0``.

    It checks in **one direction only**: a frame carrying columns the schema
    does not mention still scores 1.0. "Matches" in the old summary read as
    both directions, and it is not - use `no_extra_columns` for the other half.

    Type strings are matched case-insensitively through `TYPE_ALIASES`, so
    `Int64`, `int64`, `int` and `i64` are all the same thing.

    Parameters:
        expected_schema: A dictionary mapping column names to expected type strings.
                         Example: {"col1": "Int64", "col2": "String"}

    Directions in this module are not uniform, so state the rule explicitly
    when thresholding:

    ==================  ==============================  ===========  ======
    metric              value                           good value   rule
    ==================  ==============================  ===========  ======
    schema_match        1.0 match / 0.0 mismatch        1.0          min:
    column_existence    1.0 all present / 0.0 missing   1.0          min:
    no_extra_columns    count of unexpected columns     0            max:
    row_count_range     1 out of range / 0 in range     0            max:
    schema_drift        drift score 0.0-1.0             0.0          max:
    ==================  ==============================  ===========  ======

    `schema_match` and `column_existence` read 1 as success; `row_count_range`
    reads 1 as failure. Both are 0/1 scales in this one file.
    """

    name = "schema_match"
    input_mode = MetricInputMode.SLICE

    def __call__(
        self, df: pl.LazyFrame, expected_schema: dict[str, str]
    ) -> MetricResult:
        # We need to collect schema to check types
        schema = df.collect_schema()

        missing_cols = []
        type_mismatches = []

        for col, expected_type_str in expected_schema.items():
            if col not in schema:
                missing_cols.append(col)
                continue

            actual_type = schema[col]

            if not _types_match(expected_type_str, str(actual_type)):
                type_mismatches.append(
                    f"{col}: expected {expected_type_str}, got {actual_type}"
                )

        if missing_cols or type_mismatches:
            details = {}
            if missing_cols:
                details["missing_columns"] = missing_cols
            if type_mismatches:
                details["type_mismatches"] = type_mismatches
            return MetricResult(value=0.0, details=details)

        return MetricResult(value=1.0)


@register(
    parameters={
        "required_columns": {
            "type": list,
            "required": True,
            "description": "Column names that must be present.",
        },
    },
)
class ColumnExistence:
    """Checks if the specified columns exist in the DataFrame.

    Parameters:
        required_columns: A list of column names that must exist.
    """

    name = "column_existence"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame, required_columns: list[str]) -> MetricResult:
        schema = df.collect_schema()
        existing_cols = set(schema.names())

        missing = [col for col in required_columns if col not in existing_cols]

        if missing:
            return MetricResult(value=0.0, details={"missing_columns": missing})

        return MetricResult(value=1.0)


@register(
    parameters={
        "allowed_columns": {
            "type": list,
            "required": True,
            "description": "The only column names permitted; anything else is counted.",
        },
    },
)
class NoExtraColumns:
    """Checks if the DataFrame contains any columns NOT in the allowed list.

    Parameters:
        allowed_columns: A list of allowed column names.

    Returns:
        Count of extra columns.
    """

    name = "no_extra_columns"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame, allowed_columns: list[str]) -> MetricResult:
        schema = df.collect_schema()
        existing_cols = schema.names()
        allowed_set = set(allowed_columns)

        extra = [col for col in existing_cols if col not in allowed_set]

        if extra:
            return MetricResult(value=len(extra), details={"extra_columns": extra})

        return MetricResult(value=0)


@register
class RowCountRange:
    """Checks if the row count is within [min_rows, max_rows].

    Returns **1 when the count is out of range** and 0 when it is fine, so the
    rule is ``max: 0`` - the opposite way round from `schema_match` and
    `column_existence` in this same file, which return 1.0 for success. See the
    table on `schema_match`.

    Returns:
        0 if valid, 1 if invalid.
    """

    name = "row_count_range"
    input_mode = MetricInputMode.SLICE

    def __call__(
        self, df: pl.LazyFrame, min_rows: int | None = None, max_rows: int | None = None
    ) -> MetricResult:
        count = df.select(pl.len()).collect().item()

        if min_rows is not None and count < min_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "min_rows": min_rows}
            )

        if max_rows is not None and count > max_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "max_rows": max_rows}
            )

        return MetricResult(value=0, details={"actual_rows": count})


@register(
    input_mode=MetricInputMode.SLICE,
    parameters={
        "reference_schema": {
            "type": dict,
            "required": True,
            "description": "Mapping of column name to type string to compare against.",
        },
    },
)
def schema_drift(df: pl.LazyFrame, reference_schema: dict[str, str]) -> MetricResult:
    """Detect schema drift by comparing current schema to a reference schema.

    Calculates a drift score based on added, removed, and type-changed columns.
    A score of 0.0 indicates no drift (perfect match), while 1.0 indicates
    complete drift (all columns changed). Lower is better, so the rule is
    ``max:``.

    The denominator is the size of the **union** of the reference and current
    column sets. It used to be `max(len(reference), len(current))`, which the
    numerator can exceed - a column that is both removed and replaced counts
    twice against a denominator that counts it once::

        reference {a, b, c}, current {x, y, z}
          old:  (3 added + 3 removed) / max(3, 3) = 2.0
          new:  (3 added + 3 removed) / |union| 6 = 1.0

        reference {id, name, age}, current {id, name, email}
          old:  3 / 3 = 1.0   "complete drift", with id and name unchanged
          new:  3 / 4 = 0.75

    so the score broke the range this docstring promises, and called two
    identical columns out of three complete drift. `test_schema_drift_complete_
    change` asserted the old number with the comment "Score = 6 / 3 = 2.0 (can
    exceed 1.0)" - it recorded the contradiction rather than resolving it.

    Parameters:
        df: The DataFrame to check
        reference_schema: Dict mapping column names to expected type strings.
                         Example: {"col1": "Int64", "col2": "Utf8"}

    Returns:
        MetricResult with:
        - value: Drift score between 0.0 (no drift) and 1.0 (complete drift)
        - details: Dictionary containing:
            - added_columns: List of columns in current but not in reference
            - removed_columns: List of columns in reference but not in current
            - type_changes: List of dicts with column, expected, and actual types
            - reference_column_count: Number of columns in reference schema
            - current_column_count: Number of columns in current schema
            - drift_score: Same as value (for clarity in output)

    Raises:
        ValueError: If reference_schema is empty

    Example:
        >>> import polars as pl
        >>> df = pl.DataFrame({"id": [1], "name": ["a"], "age": [30]}).lazy()

        A schema matching the frame drifts by nothing:

        >>> reference = {"id": "Int64", "name": "String", "age": "Int64"}
        >>> schema_drift(df, reference_schema=reference).value
        0.0

        One column of four missing from the frame is a quarter of the schema:

        >>> reference["email"] = "String"
        >>> schema_drift(df, reference_schema=reference).value
        0.25
    """
    if not reference_schema:
        raise ValueError("reference_schema cannot be empty")

    # Collect current schema
    schema = df.collect_schema()
    current_cols = set(schema.names())
    reference_cols = set(reference_schema.keys())

    # Identify added and removed columns
    added_columns = sorted(current_cols - reference_cols)
    removed_columns = sorted(reference_cols - current_cols)

    # Identify type changes for columns present in both
    type_changes = []
    common_cols = reference_cols & current_cols

    for col in sorted(common_cols):
        expected_type_str = reference_schema[col]
        actual_type_str = str(schema[col])

        if not _types_match(expected_type_str, actual_type_str):
            type_changes.append(
                {
                    "column": col,
                    "expected": expected_type_str,
                    "actual": actual_type_str,
                }
            )

    # Calculate drift score. The union, not max(): every column counted in the
    # numerator has to be counted in the denominator, or the score can exceed
    # the 1.0 this function documents as its maximum.
    total_changes = len(added_columns) + len(removed_columns) + len(type_changes)
    all_cols = len(reference_cols | current_cols)
    drift_score = total_changes / all_cols if all_cols > 0 else 0.0

    # Build detailed response
    details = {
        "added_columns": added_columns,
        "removed_columns": removed_columns,
        "type_changes": type_changes,
        "reference_column_count": len(reference_cols),
        "current_column_count": len(current_cols),
        "drift_score": drift_score,
    }

    return MetricResult(value=drift_score, details=details)
