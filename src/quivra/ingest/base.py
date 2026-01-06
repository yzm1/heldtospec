from typing import Protocol, Union, runtime_checkable

import polars as pl

from ..config import DatabaseSource, FileSource

# Type alias for supported source definitions
DataSourceDefinition = Union[FileSource, DatabaseSource]


@runtime_checkable
class DataSourcePlugin(Protocol):
    """Protocol for data source plugins.

    Plugins implement this protocol to provide support for different data sources
    (file formats, databases, APIs, etc.).
    """

    def can_handle(self, source: DataSourceDefinition) -> bool:
        """Determine if this plugin can handle the given source definition.

        Args:
            source: The source configuration object.

        Returns:
            True if the plugin can handle this source, False otherwise.
        """
        ...

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        """Load data from the source into a LazyFrame.

        Args:
            source: The source configuration object.

        Returns:
            A Polars LazyFrame containing the loaded data.
        """
        ...
