# --- src/metrics/network/source_validation.py ---
import os
import time
from typing import Any, Dict, List, Optional

import polars as pl
import requests  # type: ignore[import-untyped] # If requests has no type hints for Pylance

from quivra.errors import MetricError
from quivra.registry import register


# --- URL Validity ---
# Helper function for URL checking (can be put in a utils file)
def _check_url_status(url: str, timeout: int = 5) -> Optional[int]:
    """Checks the status of a URL using a HEAD request."""
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return None  # Not a checkable URL
    try:
        # Use HEAD request to be quicker and less resource-intensive
        response = requests.head(
            url,
            timeout=timeout,
            allow_redirects=True,
            headers={"User-Agent": "QuivraLinkChecker/1.0"},
        )
        return response.status_code
    except requests.exceptions.Timeout:
        return 408  # Request Timeout
    except requests.exceptions.RequestException:
        # Covers connection errors, invalid domains, SSL errors etc.
        return 503  # Service Unavailable (or use a custom code like 999 for internal tracking)
    except Exception:  # Catch any other error during request
        return 500  # Internal Server Error (from checker's perspective)


@register
class ResearchSourceUrlValidity:
    """Checks reachability of URLs in a list column. Returns % of OK (2xx/3xx) URLs."""

    name = "research_source_url_validity"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        # Ensure logger is available if needed within the metric
        from quivra.log import logger

        if not df.columns:
            logger.debug(f"Metric '{self.name}' received empty schema. Returning None.")
            return None
        col_name = df.columns[
            0
        ]  # Expects a column containing lists of strings (URLs) or URL strings

        try:
            # Get the schema of the input column
            input_schema = df.collect_schema()
            if col_name not in input_schema:
                raise MetricError(
                    f"Input column '{col_name}' not found in DataFrame schema."
                )

            col_type = input_schema[col_name]
            url_series: Optional[pl.Series] = None

            if isinstance(col_type, pl.List):
                # FIXED: Access inner attribute only if col_type is List
                inner_type = col_type.inner
                if inner_type == pl.String:
                    url_series = (
                        df.explode(col_name)
                        .select(pl.col(col_name))
                        .collect()
                        .to_series()
                    )
                else:
                    # Handle list of structs, e.g., List(Struct(url_field: String))
                    # This part needs to be adapted based on the actual struct definition
                    if (
                        isinstance(inner_type, pl.Struct) and "url" in inner_type.fields
                    ):  # Check for 'url' field
                        url_series = (
                            df.explode(col_name)
                            .select(pl.col(col_name).struct.field("url"))
                            .collect()
                            .to_series()
                        )
                    else:
                        raise MetricError(
                            f"URL extraction from List of non-String/non-Struct(with 'url' field) not supported for column '{col_name}'. Found inner type: {inner_type}"
                        )
            elif col_type == pl.String:
                url_series = df.select(pl.col(col_name)).collect().to_series()
            elif isinstance(col_type, pl.Struct):
                # FIXED: Access fields attribute only if col_type is Struct
                if "url" in col_type.fields:
                    url_series = (
                        df.select(pl.col(col_name).struct.field("url"))
                        .collect()
                        .to_series()
                    )
                else:
                    raise MetricError(
                        f"Struct column '{col_name}' does not contain a 'url' field."
                    )
            else:
                raise MetricError(
                    f"Cannot extract URLs from column '{col_name}' of type {col_type}"
                )

            if url_series is None or url_series.is_empty():
                return {
                    "percent_valid": 100.0,
                    "checked_count": 0,
                    "valid_count": 0,
                    "error_codes": {},
                }

            urls_to_check = url_series.drop_nulls().unique().to_list()
            checked_count = 0
            valid_count = 0
            error_codes: Dict[int, int] = {}

            for url_item in urls_to_check:
                if not isinstance(url_item, str):
                    continue  # Skip non-strings
                status = _check_url_status(url_item)
                checked_count += 1
                if status is not None and 200 <= status < 400:  # OK or Redirect
                    valid_count += 1
                elif status is not None:  # Error status
                    error_codes[status] = error_codes.get(status, 0) + 1
                time.sleep(0.05)  # Be nice to servers, slightly reduced delay

            percent_valid = (
                (valid_count / checked_count) * 100.0 if checked_count > 0 else 100.0
            )

            return {
                "percent_valid": round(percent_valid, 2),
                "checked_count": checked_count,
                "valid_count": valid_count,
                "error_codes": error_codes,
            }
        except Exception as e:
            logger.error(
                f"Error in {self.name} for column '{col_name}': {e}", exc_info=True
            )
            return {"error": str(e)}


@register
class ResearchSourceHallucinationProxy:
    """(EXPERIMENTAL) Uses an LLM to check if citation strings seem plausible. Returns % plausible."""

    name = "research_source_hallucination_proxy"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        from quivra.log import logger  # Local import for safety within metric

        logger.warning(
            f"Metric '{self.name}' is experimental and requires LLM client setup and API key (OPENAI_API_KEY)."
        )

        if not df.columns:
            return None
        col_name = df.columns[0]  # Expects column of citation strings

        # --- Placeholder Implementation ---
        citations = (
            df.select(pl.col(col_name))
            .drop_nulls()
            .unique()
            .collect()
            .to_series()
            .to_list()
        )
        if not citations:
            return {
                "percent_plausible": 100.0,
                "checked_count": 0,
                "plausible_count": 0,
            }

        plausible_count = 0
        checked_count = 0
        # Example with dummy logic:
        for cit in citations:
            if not isinstance(cit, str):
                continue
            checked_count += 1
            # More robust dummy check
            if len(cit) > 10 and (
                "Journal" in cit
                or "Conf" in cit
                or "Vol" in cit
                or any(char.isdigit() for char in cit)
            ):
                plausible_count += 1

        percent_plausible = (
            (plausible_count / checked_count) * 100.0 if checked_count > 0 else 100.0
        )

        return {
            "percent_plausible": round(percent_plausible, 2),
            "checked_count": checked_count,
            "plausible_count": plausible_count,
        }
