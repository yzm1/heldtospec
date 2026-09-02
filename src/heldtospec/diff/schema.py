import polars as pl

from heldtospec.diff.models import ColumnChange, SchemaDiff


def compare_schemas(df1: pl.DataFrame, df2: pl.DataFrame) -> SchemaDiff:
    schema1 = df1.schema
    schema2 = df2.schema

    cols1 = set(schema1.keys())
    cols2 = set(schema2.keys())

    added = sorted(list(cols2 - cols1))
    removed = sorted(list(cols1 - cols2))

    # In the old frame's column order. `added`/`removed` were already sorted,
    # but `type_changes` iterated a set, so the same pair of files reported
    # their type changes in a different order every process:
    #
    #   c0,c2,c5,c4,c3,c6,c7,c1
    #   c0,c4,c6,c3,c2,c1,c7,c5
    #   c3,c1,c4,c2,c7,c0,c5,c6
    common = [col for col in schema1 if col in cols2]
    type_changes = []

    for col in common:
        t1 = str(schema1[col])
        t2 = str(schema2[col])
        if t1 != t2:
            type_changes.append(ColumnChange(col, t1, t2))

    return SchemaDiff(
        added_columns=added, removed_columns=removed, type_changes=type_changes
    )
