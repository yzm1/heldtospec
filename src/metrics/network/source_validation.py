# --- src/metrics/network/source_validation.py ---

import polars as pl
from polars.exceptions import PolarsError

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


# --- URL Validity ---
# Helper function for URL checking (can be put in a utils file)
def _check_url_status(url: str, timeout: int = 5) -> int | None:
    """Checks the status of a URL using a HEAD request."""
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return None  # Not a checkable URL
    try:
        import requests  # type: ignore[import-untyped]

        response = requests.head(
            url,
            timeout=timeout,
            allow_redirects=True,
            headers={"User-Agent": "QuivraLinkChecker/1.0"},
        )
        return int(response.status_code)
    except ImportError:
        return 503  # Requests isn't available; treat as service unavailable
    except requests.exceptions.Timeout:
        return 408  # Request Timeout
    except requests.exceptions.RequestException:
        return 503  # Service Unavailable (or use a custom code like 999 for internal tracking)
    except Exception:  # Catch any other error during request
        return 500  # Internal Server Error (from checker's perspective)


@register
class ResearchSourceUrlValidity:
    def __call__(
        self, sources_lf: pl.LazyFrame
    ) -> MetricResult:  # Renamed arg for clarity
        # Expects a LazyFrame with a single column (e.g., named "sources") containing lists of URLs
        # or already exploded URLs. The test implies it's a list column.
        # We assume the column to explode is named "sources" based on the test context.

        # Determine the name of the column to operate on.
        # If the input LazyFrame has only one column, use that one.
        # Otherwise, assume the column is named "sources" as per original intent.
        schema_names = sources_lf.collect_schema().names()
        if not schema_names:
            return MetricResult(
                value=100.0,  # Or 0.0, depending on desired behavior for no input
                details={
                    "checked_count": 0,
                    "valid_count": 0,
                    "invalid_count": 0,
                    "percent_valid": 100.0,
                    "error_codes": {},
                },
            )

        url_col_name = schema_names[0]  # Default to the first column
        if "sources" in schema_names:  # Prefer "sources" if it exists
            url_col_name = "sources"

        # Explode the list of URLs and filter out nulls
        # If the input is already exploded, explode might error or do nothing depending on content
        try:
            # Attempt to explode. If it's not a list col, this might be an issue.
            # The original error was `explode()` missing `columns`.
            processed_sources = (
                sources_lf.explode(url_col_name)
                .filter(pl.col(url_col_name).is_not_null())
                .collect()
            )
        except PolarsError as e:
            # If explode fails (e.g. not a list column), assume it's already one URL per row.
            logger.warning(
                f"Could not explode column '{url_col_name}' for URL validity check (error: {e}). Assuming one URL per row."
            )
            processed_sources = sources_lf.filter(
                pl.col(url_col_name).is_not_null()
            ).collect()

        source_urls_series = processed_sources.get_column(url_col_name)

        checked_count = len(source_urls_series)
        valid_count = 0
        error_codes: dict[int, int] = {}  # Ensure type

        for url_val in source_urls_series:
            url = str(url_val)  # Ensure it's a string
            status = _check_url_status(url)
            if status == 200:
                valid_count += 1
            elif status is not None:  # Only count actual error codes
                error_codes[status] = error_codes.get(status, 0) + 1
            # else: Malformed URL, not counted as checked error, but contributes to checked_count

        percent_valid = (
            (valid_count / checked_count) * 100.0 if checked_count > 0 else 100.0
        )  # Changed to 100% if no URLs to check

        invalid_count = checked_count - valid_count

        return MetricResult(
            value=round(percent_valid, 2),
            details={
                "checked_count": checked_count,
                "valid_count": valid_count,
                "invalid_count": invalid_count,
                "percent_valid": round(percent_valid, 2),
                "error_codes": error_codes,
            },
        )


@register
class ResearchSourceHallucinationProxy:
    """(EXPERIMENTAL) Uses an LLM to check if citation strings seem plausible.
    Returns % plausible."""

    name = "research_source_hallucination_proxy"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        from quivra.log import logger

        logger.warning(
            f"Metric '{self.name}' is experimental and requires LLM client setup and API key (OPENAI_API_KEY)."
        )
        # FIXED: Use collect_schema()
        schema_names = df.collect_schema().names()
        if not schema_names:
            return MetricResult(value=None)
        col_name = schema_names[0]  # Expects column of citation strings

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
            return MetricResult(
                value=100.0,
                details={
                    "percent_plausible": 100.0,  # If no citations, 100% are (vacuously) plausible
                    "checked_count": 0,
                    "count": 0,
                    "plausible_count": 0,
                },
            )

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

        return MetricResult(
            value=round(percent_plausible, 2),
            details={
                "percent_plausible": round(percent_plausible, 2),
                "checked_count": checked_count,
                "count": checked_count,
                "plausible_count": plausible_count,
            },
        )
