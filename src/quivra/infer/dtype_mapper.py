import polars as pl


def map_polars_dtype(dtype: pl.DataType) -> str:
    """Maps Polars DataType to a generic Quivra type string."""
    if dtype in (
        pl.Int8,
        pl.Int16,
        pl.Int32,
        pl.Int64,
        pl.UInt8,
        pl.UInt16,
        pl.UInt32,
        pl.UInt64,
    ):
        return "integer"
    elif dtype in (pl.Float32, pl.Float64):
        return "float"
    elif dtype == pl.Boolean:
        return "boolean"
    elif dtype in (pl.Utf8, pl.String):
        return "string"
    elif dtype == pl.Date:
        return "date"
    elif dtype in (pl.Datetime, pl.Duration):
        return "datetime"
    elif dtype == pl.Time:
        return "time"
    elif isinstance(dtype, (pl.List, pl.Array)):
        return "list"
    elif isinstance(dtype, pl.Struct):
        return "struct"
    elif dtype == pl.Null:
        return "null"
    elif dtype == pl.Categorical:
        return "categorical"
    elif dtype == pl.Object:
        return "object"
    else:
        return str(dtype).lower()
