from datetime import datetime

import polars as pl
import pytest

from quivra.infer.engine import SchemaInferer
from quivra.infer.strategy import InferenceStrategy
from quivra.infer.types import ColumnProfile, InferredSchema


@pytest.fixture
def sample_df():
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "name": ["Alice", "Bob", None, "David", "Eve"],
            "age": [25, 30, 35, None, 40],
            "is_active": [True, False, True, True, False],
            "category": ["A", "B", "A", "A", "B"],
            "score": [85.5, 90.0, 88.5, 92.0, 89.5],
        }
    )


def test_inference_strict(sample_df):
    inferer = SchemaInferer(strategy=InferenceStrategy.STRICT)
    schema = inferer.infer(sample_df)

    assert isinstance(schema, InferredSchema)
    assert len(schema.columns) == 6
    assert schema.row_sample_size == 5

    # Check ID column (Integer, Unique, Not Null)
    id_col = next(c for c in schema.columns if c.name == "id")
    assert id_col.inferred_type == "integer"
    assert id_col.nullable is False
    assert id_col.unique_percentage == 1.0
    assert id_col.min_value == 1
    assert id_col.max_value == 5

    # Check Name column (String, Nullable)
    name_col = next(c for c in schema.columns if c.name == "name")
    assert name_col.inferred_type == "string"
    assert name_col.nullable is True
    assert name_col.null_percentage == 0.2

    # Check Category (Enum detection)
    cat_col = next(c for c in schema.columns if c.name == "category")
    assert cat_col.allowed_values == ["A", "B"]


def test_inference_relaxed(sample_df):
    inferer = SchemaInferer(strategy=InferenceStrategy.RELAXED)
    schema = inferer.infer(sample_df)

    # ID should be nullable in RELAXED mode even if no nulls seen?
    # My implementation:
    # if self.strategy == InferenceStrategy.RELAXED and not nullable:
    #     nullable = True

    id_col = next(c for c in schema.columns if c.name == "id")
    assert id_col.nullable is True


def test_empty_df():
    df = pl.DataFrame({"a": [], "b": []}, schema={"a": pl.Int64, "b": pl.Utf8})
    inferer = SchemaInferer()
    schema = inferer.infer(df)

    assert len(schema.columns) == 2
    assert schema.row_sample_size == 0

    a_col = next(c for c in schema.columns if c.name == "a")
    assert a_col.null_percentage == 0.0
    assert a_col.unique_percentage == 0.0
    assert a_col.min_value is None
