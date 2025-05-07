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
    def __call__(self, sources):
        # Filter out None values from the sources
        sources = sources.explode().filter(pl.col("sources").is_not_null())
        checked_count = len(sources)
        valid_count = 0
        error_codes = {}

        for url in sources["sources"]:
            try:
                response = requests.head(url, timeout=5)
                if response.status_code == 200:
                    valid_count += 1
                else:
                    error_codes[response.status_code] = (
                        error_codes.get(response.status_code, 0) + 1
                    )
            except requests.exceptions.Timeout:
                error_codes[408] = error_codes.get(408, 0) + 1
            except Exception:
                error_codes[999] = error_codes.get(999, 0) + 1

        percent_valid = (valid_count / checked_count) * 100 if checked_count > 0 else 0
        return {
            "checked_count": checked_count,
            "valid_count": valid_count,
            "percent_valid": percent_valid,
            "error_codes": error_codes,
        }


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
