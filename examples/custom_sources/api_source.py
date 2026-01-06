import polars as pl
import requests

from quivra.config import FileSource
from quivra.ingest import DataSourceDefinition, DataSourcePlugin, register_source
from quivra.log import logger


@register_source
class RestApiPlugin:
    """
    A custom data source plugin that fetches JSON data from a REST API.
    It handles paths starting with 'http://' or 'https://' and ending with '.json-api'.

    Example config:
      files:
        - alias: users
          path: "https://jsonplaceholder.typicode.com/users.json-api"
    """

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        # Check for a specific marker extension or scheme to distinguish from standard JSON loader
        return source.path.endswith(".json-api")

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        if not isinstance(source, FileSource):
            raise ValueError("Source must be a FileSource")

        url = source.path.replace(".json-api", "")
        logger.info(f"Fetching data from API: {url}")

        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()

            # Convert to Polars DataFrame
            df = pl.DataFrame(data)
            return df.lazy()

        except Exception as e:
            logger.error(f"Failed to fetch data from API: {e}")
            raise
