import polars as pl


def map_polars_dtype(dtype: pl.DataType) -> str:
    """Maps Polars DataType to a generic HeldToSpec type string."""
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
    elif dtype == pl.Datetime:
        return "datetime"
    elif dtype == pl.Duration:
        # A Duration is an elapsed time, not a point in time. Mapping it to
        # "datetime" typed every duration column as a timestamp, and made the
        # generated contract unverifiable against its own data even after the
        # parameterised-type fix, because "datetime" is not a Duration.
        return "duration"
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
