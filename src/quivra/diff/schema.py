import polars as pl

from quivra.diff.models import ColumnChange, SchemaDiff


def compare_schemas(df1: pl.DataFrame, df2: pl.DataFrame) -> SchemaDiff:
    schema1 = df1.schema
    schema2 = df2.schema

    cols1 = set(schema1.keys())
    cols2 = set(schema2.keys())

    added = sorted(list(cols2 - cols1))
    removed = sorted(list(cols1 - cols2))

    common = cols1.intersection(cols2)
    type_changes = []

    for col in common:
        t1 = str(schema1[col])
        t2 = str(schema2[col])
        if t1 != t2:
            type_changes.append(ColumnChange(col, t1, t2))

    return SchemaDiff(
        added_columns=added, removed_columns=removed, type_changes=type_changes
    )
