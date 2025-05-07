import polars as pl
from quivra.registry import register
from quivra.errors import MetricError
import requests # Requires 'requests' to be installed
import time
import os
from typing import Optional, List, Dict, Any

# --- URL Validity ---
# Helper function for URL checking (can be put in a utils file)
def _check_url_status(url: str, timeout: int = 5) -> Optional[int]:
    if not url or not url.startswith(('http://', 'https://')):
        return None # Not a checkable URL
    try:
        # Use HEAD request to be quicker and less resource-intensive
        response = requests.head(url, timeout=timeout, allow_redirects=True, headers={'User-Agent': 'QuivraLinkChecker/1.0'})
        return response.status_code
    except requests.exceptions.Timeout:
        return 408 # Request Timeout
    except requests.exceptions.RequestException:
        # Covers connection errors, invalid domains, SSL errors etc.
        return 503 # Service Unavailable (or use a custom code like 999)
    except Exception: # Catch any other error during request
        return 500 # Internal Server Error (from checker's perspective)

@register
class ResearchSourceUrlValidity:
    """Checks reachability of URLs in a list column. Returns % of OK (2xx/3xx) URLs."""
    name = "research_source_url_validity"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        if not df.columns: return None
        col_name = df.columns[0] # Expects a column containing lists of strings (URLs)

        try:
            # We expect a column which might be a list of strings, or maybe a list of structs
            # containing a URL field. Let's assume list of strings first.
            # If it's list of structs like {'research_sources': url}, need to adjust access.
            
            # Check if column type is List(String) or potentially Struct needs inspection
            if not isinstance(df.schema[col_name], (pl.List, pl.Struct)):
                 raise MetricError(f"Input column '{col_name}' must be List(String) or Struct containing URLs")

            # Explode list if necessary, extract URL string
            url_series = None
            if isinstance(df.schema[col_name], pl.List):
                 # Assume inner type is String for now
                 if df.schema[col_name].inner == pl.String:
                      url_series = df.explode(col_name).select(pl.col(col_name)).collect().to_series()
                 else: # Need to handle list of structs case
                     # Example: df might have column research_sources = List(Struct(url_field: String))
                     # Need to explode and then select struct field
                     # url_series = df.explode(col_name).select(pl.col(col_name).struct.field("url_field")).collect().to_series()
                     raise MetricError("URL extraction from List(Struct) not fully implemented yet. Adapt metric.")
            # If input df already has URL strings directly (e.g. after processing)
            elif df.schema[col_name] == pl.String:
                 url_series = df.select(pl.col(col_name)).collect().to_series()
            else: # Handle struct case, assuming a field contains the URL
                 # Example: if col_name is 'source_info' = Struct(url: String, title: String)
                 if isinstance(df.schema[col_name], pl.Struct) and 'url' in df.schema[col_name].fields:
                      url_series = df.select(pl.col(col_name).struct.field('url')).collect().to_series()
                 else:
                     raise MetricError(f"Cannot extract URLs from column '{col_name}' of type {df.schema[col_name]}")


            if url_series is None or url_series.is_empty():
                return {"percent_valid": 100.0, "checked_count": 0, "valid_count": 0, "error_codes": {}}

            urls_to_check = url_series.drop_nulls().unique().to_list()
            checked_count = 0
            valid_count = 0
            error_codes: Dict[int, int] = {}
            
            from quivra.log import logger # Local import for safety

            for url in urls_to_check:
                if not isinstance(url, str): continue # Skip non-strings
                status = _check_url_status(url)
                checked_count += 1
                if status is not None and 200 <= status < 400: # OK or Redirect
                    valid_count += 1
                elif status is not None: # Error status
                    error_codes[status] = error_codes.get(status, 0) + 1
                # Be nice to servers
                time.sleep(0.1) # Small delay between requests

            percent_valid = (valid_count / checked_count) * 100.0 if checked_count > 0 else 100.0
            
            return {
                "percent_valid": round(percent_valid, 2),
                "checked_count": checked_count,
                "valid_count": valid_count,
                "error_codes": error_codes # Counts of different error codes encountered
            }
        except Exception as e:
             from quivra.log import logger
             logger.error(f"Error in {self.name} for column '{col_name}': {e}")
             # Optionally include error details in the output dict
             return {"error": str(e)}


@register
class ResearchSourceHallucinationProxy:
    """(EXPERIMENTAL) Uses an LLM to check if citation strings seem plausible. Returns % plausible."""
    name = "research_source_hallucination_proxy"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        # --- Requires significant setup ---
        # 1. LLM client (e.g., OpenAI, Anthropic) configured with API keys (use environment variables!)
        # 2. `openai` or `anthropic` package installed.
        # 3. Careful prompt engineering.
        # 4. Error handling for API calls.
        # 5. Cost considerations.
        # --- Placeholder Implementation ---
        from quivra.log import logger
        logger.warning(f"Metric '{self.name}' is experimental and requires LLM client setup.")
        
        if not df.columns: return None
        col_name = df.columns[0] # Expects column of citation strings

        # Placeholder: Simulate LLM call - replace with actual API calls
        citations = df.select(pl.col(col_name)).drop_nulls().unique().collect().to_series().to_list()
        if not citations: return {"percent_plausible": 100.0, "checked_count": 0, "plausible_count": 0}

        plausible_count = 0
        checked_count = 0
        # Example with dummy logic: Assume plausible if contains 'Journal' or 'Conf.' or digits
        for cit in citations:
            if not isinstance(cit, str): continue
            checked_count += 1
            if "Journal" in cit or "Conf." in cit or any(char.isdigit() for char in cit):
                plausible_count += 1
        
        percent_plausible = (plausible_count / checked_count) * 100.0 if checked_count > 0 else 100.0

        return {"percent_plausible": round(percent_plausible, 2), "checked_count": checked_count, "plausible_count": plausible_count}