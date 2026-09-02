import polars as pl
import pytest

from heldtospec.metrics.schema_checks import (
    ColumnExistence,
    NoExtraColumns,
    RowCountRange,
    SchemaMatch,
    schema_drift,
)


def test_schema_match_success():
    df = pl.LazyFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
    # Polars infers Int64 and Utf8 (or String)

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col1": "Int64", "col2": "Utf8"})

    if result.value == 0.0:
        print(result.details)

    assert result.value == 1.0


def test_schema_match_failure_type():
    df = pl.LazyFrame(
        {
            "col1": [1.0, 2.0, 3.0],  # Float64
            "col2": ["a", "b", "c"],
        }
    )

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col1": "Int64"})

    assert result.value == 0.0
    assert "type_mismatches" in result.details
    assert any("expected Int64" in m for m in result.details["type_mismatches"])


def test_schema_match_failure_missing():
    df = pl.LazyFrame({"col1": [1, 2, 3]})

    metric = SchemaMatch()
    result = metric(df, expected_schema={"col2": "Utf8"})

    assert result.value == 0.0
    assert "missing_columns" in result.details
    assert "col2" in result.details["missing_columns"]


def test_column_existence_success():
    df = pl.LazyFrame({"col1": [1], "col2": [2]})
    metric = ColumnExistence()
    result = metric(df, required_columns=["col1", "col2"])
    assert result.value == 1.0


def test_column_existence_failure():
    df = pl.LazyFrame({"col1": [1]})
    metric = ColumnExistence()
    result = metric(df, required_columns=["col1", "col2"])
    assert result.value == 0.0
    assert "missing_columns" in result.details
    assert "col2" in result.details["missing_columns"]


def test_no_extra_columns_success():
    df = pl.LazyFrame({"col1": [1], "col2": [2]})
    metric = NoExtraColumns()
    result = metric(df, allowed_columns=["col1", "col2", "col3"])
    assert result.value == 0


def test_no_extra_columns_failure():
    df = pl.LazyFrame({"col1": [1], "col2": [2], "extra": [3]})
    metric = NoExtraColumns()
    result = metric(df, allowed_columns=["col1", "col2"])
    assert result.value == 1
    assert "extra_columns" in result.details
    assert "extra" in result.details["extra_columns"]


def test_row_count_range():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5]})
    metric = RowCountRange()

    # Valid
    assert metric(df, min_rows=1, max_rows=10).value == 0
    assert metric(df, min_rows=5).value == 0
    assert metric(df, max_rows=5).value == 0

    # Invalid min
    res = metric(df, min_rows=6)
    assert res.value == 1
    assert res.details["actual_rows"] == 5

    # Invalid max
    res = metric(df, max_rows=4)
    assert res.value == 1
    assert res.details["actual_rows"] == 5


# ============================================================================
# schema_drift Tests
# ============================================================================


def test_schema_drift_no_change():
    """Test that identical schemas return 0.0 drift."""
    df = pl.LazyFrame(
        {"id": [1, 2, 3], "name": ["Alice", "Bob", "Charlie"], "age": [25, 30, 35]}
    )

    reference = {"id": "Int64", "name": "Utf8", "age": "Int64"}

    result = schema_drift(df, reference_schema=reference)

    assert result.value == 0.0
    assert result.details["drift_score"] == 0.0
    assert result.details["added_columns"] == []
    assert result.details["removed_columns"] == []
    assert result.details["type_changes"] == []
    assert result.details["reference_column_count"] == 3
    assert result.details["current_column_count"] == 3


def test_schema_drift_added_columns():
    """Test detection of newly added columns."""
    df = pl.LazyFrame(
        {
            "id": [1, 2, 3],
            "name": ["Alice", "Bob", "Charlie"],
            "age": [25, 30, 35],
            "email": ["a@test.com", "b@test.com", "c@test.com"],
            "city": ["NYC", "LA", "SF"],
        }
    )

    reference = {"id": "Int64", "name": "Utf8", "age": "Int64"}

    result = schema_drift(df, reference_schema=reference)

    # 2 added columns out of max(3, 5) = 5
    expected_score = 2 / 5
    assert result.value == pytest.approx(expected_score)
    assert result.details["added_columns"] == ["city", "email"]
    assert result.details["removed_columns"] == []
    assert result.details["type_changes"] == []
    assert result.details["reference_column_count"] == 3
    assert result.details["current_column_count"] == 5


def test_schema_drift_removed_columns():
    """Test detection of removed columns."""
    df = pl.LazyFrame({"id": [1, 2, 3]})

    reference = {"id": "Int64", "name": "Utf8", "age": "Int64"}

    result = schema_drift(df, reference_schema=reference)

    # 2 removed columns out of max(3, 1) = 3
    expected_score = 2 / 3
    assert result.value == pytest.approx(expected_score)
    assert result.details["added_columns"] == []
    assert result.details["removed_columns"] == ["age", "name"]
    assert result.details["type_changes"] == []
    assert result.details["reference_column_count"] == 3
    assert result.details["current_column_count"] == 1


def test_schema_drift_type_changes():
    """Test detection of column type changes."""
    df = pl.LazyFrame(
        {
            "id": [1, 2, 3],
            "name": ["Alice", "Bob", "Charlie"],
            "amount": [10.5, 20.3, 30.7],  # Float64
        }
    )

    reference = {
        "id": "Int64",
        "name": "Utf8",
        "amount": "Int64",  # Expected Int64, got Float64
    }

    result = schema_drift(df, reference_schema=reference)

    # 1 type change out of max(3, 3) = 3
    expected_score = 1 / 3
    assert result.value == pytest.approx(expected_score)
    assert result.details["added_columns"] == []
    assert result.details["removed_columns"] == []
    assert len(result.details["type_changes"]) == 1
    assert result.details["type_changes"][0]["column"] == "amount"
    assert result.details["type_changes"][0]["expected"] == "Int64"
    assert result.details["type_changes"][0]["actual"] == "Float64"


def test_schema_drift_multiple_changes():
    """Test combination of added, removed, and changed columns."""
    df = pl.LazyFrame(
        {
            "id": [1, 2, 3],
            "amount": [10.5, 20.3, 30.7],  # Float64, expected Int64
            "status": ["active", "inactive", "active"],  # New column
        }
    )

    reference = {
        "id": "Int64",
        "name": "Utf8",  # Removed
        "amount": "Int64",  # Type changed
    }

    result = schema_drift(df, reference_schema=reference)

    # 1 added + 1 removed + 1 changed = 3, over the union
    # {id, name, amount, status} = 4. This re-derived the implementation's own
    # formula rather than asserting a meaning, and the old answer was 3/3 =
    # 1.0 - "complete drift" for a schema where `id` is untouched.
    expected_score = 3 / 4
    assert result.value == pytest.approx(expected_score)
    assert result.details["added_columns"] == ["status"]
    assert result.details["removed_columns"] == ["name"]
    assert len(result.details["type_changes"]) == 1
    assert result.details["type_changes"][0]["column"] == "amount"


def test_schema_drift_complete_change():
    """Test completely different schemas."""
    df = pl.LazyFrame({"x": [1, 2, 3], "y": [4, 5, 6], "z": [7, 8, 9]})

    reference = {"a": "Int64", "b": "Utf8", "c": "Float64"}

    result = schema_drift(df, reference_schema=reference)

    # ASSERTED THE DEFECT: this said "Score = 6 / 3 = 2.0 (can exceed 1.0)"
    # while schema_drift's own docstring promises 0.0 to 1.0. The denominator
    # is the union now, so completely disjoint schemas score exactly 1.0 -
    # complete drift, which is what the function says 1.0 means.
    assert result.value == pytest.approx(1.0)
    assert result.details["added_columns"] == ["x", "y", "z"]
    assert result.details["removed_columns"] == ["a", "b", "c"]
    assert result.details["type_changes"] == []


def test_schema_drift_empty_current():
    """Test handling of empty current schema (all columns removed)."""
    df = pl.LazyFrame()  # Empty schema

    reference = {"id": "Int64", "name": "Utf8"}

    result = schema_drift(df, reference_schema=reference)

    # 2 removed columns out of max(2, 0) = 2
    expected_score = 2 / 2  # = 1.0
    assert result.value == pytest.approx(expected_score)
    assert result.details["added_columns"] == []
    assert result.details["removed_columns"] == ["id", "name"]
    assert result.details["type_changes"] == []
    assert result.details["reference_column_count"] == 2
    assert result.details["current_column_count"] == 0


def test_schema_drift_type_normalization():
    """Test that type aliases are handled correctly."""
    df = pl.LazyFrame(
        {
            "id": [1, 2, 3],
            "name": ["Alice", "Bob", "Charlie"],
            "active": [True, False, True],
            "score": [10.5, 20.3, 30.7],
        }
    )

    # Use type aliases in reference schema
    reference = {
        "id": "int",  # Alias for Int64
        "name": "string",  # Alias for Utf8
        "active": "bool",  # Alias for Boolean
        "score": "float",  # Alias for Float64
    }

    result = schema_drift(df, reference_schema=reference)

    # All types should match after normalization
    assert result.value == 0.0
    assert result.details["type_changes"] == []


def test_schema_drift_case_insensitive():
    """Test that type comparison is case-insensitive."""
    df = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Charlie"]})

    # Use different case in reference schema
    reference = {
        "id": "int64",  # Lowercase
        "name": "UTF8",  # Uppercase
    }

    result = schema_drift(df, reference_schema=reference)

    # Types should match after case normalization
    assert result.value == 0.0
    assert result.details["type_changes"] == []


def test_schema_drift_empty_reference():
    """Test that empty reference schema raises error."""
    df = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Charlie"]})

    with pytest.raises(ValueError, match="reference_schema cannot be empty"):
        schema_drift(df, reference_schema={})


class TestTheDriftScoreStaysInsideItsDocumentedRange:
    """`schema_drift` documents "0.0 (no drift) ... 1.0 (complete drift)" and
    returned 2.0. The denominator was `max(len(reference), len(current))`,
    which the numerator can exceed: a column that is both removed and replaced
    counts twice above and once below."""

    def _drift(self, reference, current_columns):
        import polars as pl

        from heldtospec.metrics.schema_checks import schema_drift

        frame = pl.LazyFrame({name: [1] for name in current_columns})
        return schema_drift(frame, reference_schema=reference)

    def test_disjoint_schemas_score_exactly_one(self):
        assert self._drift(
            {"a": "Int64", "b": "Int64", "c": "Int64"}, ["x", "y", "z"]
        ).value == pytest.approx(1.0)

    def test_a_partial_change_is_not_called_complete(self):
        """`id` and `name` are untouched. 1 added + 1 removed = 2 changes over
        the union {id, name, age, email} = 4, so 0.5. The old denominator was
        max(3, 3) = 3, giving 0.667 - and with a type change on top of it, the
        existing `test_schema_drift_multiple_changes` scenario reached exactly
        1.0, "complete drift", for a schema that still shared two columns."""
        result = self._drift(
            {"id": "Int64", "name": "Int64", "age": "Int64"}, ["id", "name", "email"]
        )
        assert result.value == pytest.approx(0.5)

    @pytest.mark.parametrize(
        ("reference", "current"),
        [
            ({"a": "Int64"}, ["a"]),
            ({"a": "Int64"}, ["b"]),
            ({"a": "Int64", "b": "Int64"}, ["c", "d"]),
            ({"a": "Int64", "b": "Int64"}, ["c", "d", "e", "f"]),
            ({"a": "Int64", "b": "Int64", "c": "Int64"}, []),
            ({"a": "Int64"}, ["a", "b", "c", "d", "e"]),
        ],
    )
    def test_the_score_never_leaves_zero_to_one(self, reference, current):
        """The property, stated once rather than case by case."""
        value = self._drift(reference, current).value
        assert 0.0 <= value <= 1.0, value

    def test_an_identical_schema_is_still_zero(self):
        """The case that must not move."""
        assert self._drift({"a": "Int64", "b": "Int64"}, ["a", "b"]).value == 0.0


class TestTypeSpellingsThatAConfigWouldReasonablyUse:
    """The alias table held four entries, so the most natural Python spellings
    were reported as type mismatches::

        expected s='str' -> 0.0  ['s: expected str, got String']
        expected i='i64' -> 0.0  ['i: expected i64, got Int64']

    while 'string', 'int' and 'STRING' were accepted.
    """

    @pytest.mark.parametrize(
        "spelling", ["String", "Utf8", "str", "string", "STRING", "text", " str "]
    )
    def test_every_reasonable_spelling_of_a_string_column_matches(self, spelling):
        import polars as pl

        from heldtospec.metrics.schema_checks import SchemaMatch

        frame = pl.LazyFrame({"s": ["x"]})
        assert SchemaMatch()(frame, expected_schema={"s": spelling}).value == 1.0

    @pytest.mark.parametrize(
        "spelling", ["Int64", "int64", "int", "i64", "integer", "INT"]
    )
    def test_every_reasonable_spelling_of_an_int_column_matches(self, spelling):
        import polars as pl

        from heldtospec.metrics.schema_checks import SchemaMatch

        frame = pl.LazyFrame({"i": [1]})
        assert SchemaMatch()(frame, expected_schema={"i": spelling}).value == 1.0

    @pytest.mark.parametrize(
        "spelling", ["Float64", "float64", "float", "f64", "double"]
    )
    def test_every_reasonable_spelling_of_a_float_column_matches(self, spelling):
        import polars as pl

        from heldtospec.metrics.schema_checks import SchemaMatch

        frame = pl.LazyFrame({"f": [1.0]})
        assert SchemaMatch()(frame, expected_schema={"f": spelling}).value == 1.0

    def test_a_genuinely_wrong_type_still_fails(self):
        """The case that must keep failing - aliases must not swallow real
        mismatches."""
        import polars as pl

        from heldtospec.metrics.schema_checks import SchemaMatch

        result = SchemaMatch()(
            pl.LazyFrame({"i": [1]}), expected_schema={"i": "String"}
        )
        assert result.value == 0.0
        assert "expected String, got Int64" in result.details["type_mismatches"][0]

    def test_every_polars_dtype_name_matches_itself(self):
        """Discovered, not listed: a dtype added to Polars tomorrow is covered
        without editing the alias table, because its own name always works."""
        import polars as pl

        from heldtospec.metrics.schema_checks import _normalize_type

        simple = [
            pl.Int8,
            pl.Int16,
            pl.Int32,
            pl.Int64,
            pl.UInt8,
            pl.UInt16,
            pl.UInt32,
            pl.UInt64,
            pl.Float32,
            pl.Float64,
            pl.Boolean,
            pl.String,
            pl.Binary,
            pl.Date,
        ]
        assert simple, "guard: the dtype list must not be empty"
        for dtype in simple:
            assert _normalize_type(dtype.__name__) == _normalize_type(str(dtype()))

    def test_an_alias_never_maps_two_different_dtypes_together(self):
        """A table that collapsed Int32 and Int64 would hide real drift."""
        from heldtospec.metrics.schema_checks import TYPE_ALIASES, _normalize_type

        assert _normalize_type("i32") != _normalize_type("i64")
        assert _normalize_type("f32") != _normalize_type("f64")
        assert _normalize_type("str") != _normalize_type("int")
        assert len(set(TYPE_ALIASES.values())) > 1


class TestSchemaMatchChecksOneDirectionOnly:
    def test_an_unexpected_column_does_not_fail_the_match(self):
        """Documented now: use `no_extra_columns` for the other half."""
        import polars as pl

        from heldtospec.metrics.schema_checks import SchemaMatch

        frame = pl.LazyFrame({"a": [1], "surprise": [2]})
        assert SchemaMatch()(frame, expected_schema={"a": "Int64"}).value == 1.0

    def test_no_extra_columns_catches_what_schema_match_ignores(self):
        import polars as pl

        from heldtospec.metrics.schema_checks import NoExtraColumns

        frame = pl.LazyFrame({"a": [1], "surprise": [2]})
        result = NoExtraColumns()(frame, allowed_columns=["a"])
        assert result.value == 1
        assert result.details["extra_columns"] == ["surprise"]

    def test_the_two_zero_one_conventions_disagree_on_the_same_bad_frame(self):
        """schema_match reads 1 as success; row_count_range reads 1 as
        failure, and both live in this file."""
        import polars as pl

        from heldtospec.metrics.schema_checks import RowCountRange, SchemaMatch

        frame = pl.LazyFrame({"a": ["not an int"]})
        assert SchemaMatch()(frame, expected_schema={"a": "Int64"}).value == 0.0
        assert RowCountRange()(frame, min_rows=99).value == 1
