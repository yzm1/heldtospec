import polars as pl
import requests

from heldtospec.config import FileSource
from heldtospec.ingest import DataSourceDefinition, register_source
from heldtospec.log import logger


@register_source
class RestApiPlugin:
    """
    A custom data source plugin that fetches JSON data from a REST API.
    It handles any path ending with '.json-api': an http:// or https:// URL with
    that marker appended, which it strips before fetching.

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
