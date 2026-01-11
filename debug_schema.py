import polars as pl

from metrics.schema_checks import SchemaMatch

df = pl.LazyFrame(
    {
        "col1": [1.0, 2.0, 3.0],  # Float64
        "col2": ["a", "b", "c"],
    }
)

metric = SchemaMatch()
result = metric(df, expected_schema={"col1": "Int64"})
print(result.details["type_mismatches"])
