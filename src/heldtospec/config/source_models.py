"""Where the data comes from: file, database, and how they are joined.

Split out of `models.py`, which reached the 900-line maintainability limit
after the namespace rename -- the same reason `runtime_models.py` exists.
These four models are the natural seam: they describe an input and depend on
nothing in this package but `SamplingConfig`.

`models.py` re-exports every name here, so `from heldtospec.config.models
import FileSource` keeps working.
"""

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from ..sampling import SamplingConfig


class FileSource(BaseModel):
    """Configuration for a data source file.

    Attributes:
        alias: Unique identifier for this data source.
        path: File path or URL (s3://, http://).
        cols: Columns to select ("All", "None", or list of names).
        rename: Dictionary mapping old column names to new names.
        row_filter: Optional SQL-like filter expression (e.g., "age > 21").
        data_path: Path to data list within JSON/YAML structure (e.g. "results.items").
        xpath: XPath expression for extracting records from XML.
        json_prefix: ijson-style prefix for streaming large JSON files.
        json_columns_to_normalize: List of JSON/Struct columns to flatten/normalize.
        table: Table name for database or multi-component sources (e.g. SQLite).
        query: SQL query for database sources.
        sampling: Configuration for downsampling the data.
    """

    alias: str = Field(description="Unique identifier for this data source")
    path: str = Field(description="File path or URL")
    cols: list[str] | Literal["All", "None"] = Field(
        default="All",
        description="Columns to load, or 'All'/'None' for the corresponding selection.",
    )
    rename: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping from source column names to names used during validation.",
    )
    row_filter: str | None = Field(
        default=None,
        alias="row_query",
        description="Optional Polars SQL predicate applied after loading the source.",
    )
    data_path: str | None = Field(
        default=None,
        description="Dotted path selecting the record collection in JSON, YAML, or TOML.",
    )
    xpath: str | None = Field(
        default=None,
        description="XPath expression selecting record elements from an XML document.",
    )
    json_prefix: str | None = Field(
        default=None,
        description="ijson-style prefix path for streaming large JSON files. "
        "Examples: 'item' for top-level arrays, 'data.records.item' for nested arrays. "
        "When set, enables streaming mode via ijson (requires heldtospec[streaming]).",
    )
    json_columns_to_normalize: list[str] | None = Field(
        default=None,
        description="Struct or JSON columns to flatten after loading.",
    )
    table: str | None = Field(
        default=None,
        description="Table to read from a database or table-format source.",
    )
    query: str | None = Field(
        default=None,
        description="SQL query to execute instead of reading a complete table.",
    )
    sampling: SamplingConfig | None = Field(
        default=None,
        description="Optional source-level sampling configuration.",
    )

    @model_validator(mode="after")
    def _table_and_query_are_mutually_exclusive(self) -> "FileSource":
        if self.table is not None and self.query is not None:
            raise ValueError("table and query are mutually exclusive")
        return self

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class DatabaseSource(BaseModel):
    alias: str = Field(description="Unique alias used to address this query result.")
    connection_uri: str = Field(
        description="Database connection URI; use environment expansion for secrets."
    )
    query: str = Field(description="SQL query whose result becomes this source.")
    row_filter: str | None = Field(
        default=None,
        description="Optional predicate applied to the loaded query result.",
    )
    cols: list[str] | Literal["All", "None"] = Field(
        default="All",
        description="Columns to retain from the query result.",
    )
    rename: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping from query-result column names to validation names.",
    )
    sampling: SamplingConfig | None = Field(
        default=None,
        description="Optional sampling applied to the query result.",
    )

    model_config = ConfigDict(extra="forbid")


class JoinRule(BaseModel):
    """A join between two file aliases within a data source.

    `outer` is accepted and still works, but Polars renamed it to `full` in
    0.20.29 and warns on every use. Both spellings are allowed here so
    existing configs keep loading; `outer` is normalised to `full` before
    reaching Polars.
    """

    left: str = Field(description="Left join key in '<source alias>.<column>' form.")
    right: str = Field(description="Right join key in '<source alias>.<column>' form.")
    how: Literal["inner", "left", "right", "outer", "full", "cross", "semi", "anti"] = (
        Field(
            default="inner",
            description="Join strategy; 'outer' is accepted as a deprecated alias of 'full'.",
        )
    )

    model_config = ConfigDict(extra="forbid")

    @property
    def polars_how(
        self,
    ) -> Literal["inner", "left", "right", "full", "cross", "semi", "anti"]:
        """The join type as Polars spells it today."""
        return "full" if self.how == "outer" else self.how


class DataSourceDefinition(BaseModel):
    """Data source definition.

    Attributes:
        name: Data source name/alias
        files: List of file or database sources
        join: Join rules for multiple sources
    """

    name: str = Field(description="Unique dataset name referenced by validation tasks.")
    files: list[FileSource | DatabaseSource] = Field(
        description="File, table, or query sources used to construct this dataset."
    )
    join: list[JoinRule] = Field(
        default_factory=list,
        description="Ordered joins combining multiple source aliases.",
    )
    model_config = ConfigDict(extra="forbid")
