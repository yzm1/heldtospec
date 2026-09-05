# --- src/metrics/network/source_validation.py ---
"""Metrics that look at citation and URL columns.

`research_source_url_validity` is the only metric in heldtospec that opens a
network connection, and the addresses it connects to come out of the file
being validated. That is off by default - see the metric's docstring.
"""

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

import polars as pl
from polars.exceptions import PolarsError

from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register

#: How many URLs a single run will check. Each check is a separate blocking
#: request, so an uncapped column of 10,000 URLs is up to 10,000 x `timeout`
#: seconds - over thirteen hours at the five-second default.
DEFAULT_MAX_URLS = 100


def _is_private_host(host: str) -> bool:
    """True when a hostname resolves anywhere that is not the public internet.

    Loopback, link-local (which is where cloud instance-metadata services
    live), private ranges and reserved space. Resolution failures count as
    private: refusing to connect is the safe answer when we cannot tell.

    The host is **resolved before it is judged**, which is what defeats the
    usual spellings of an internal address: `2130706433`, `0177.0.0.1`,
    `127.1`, `localhost` and `[::ffff:127.0.0.1]` all arrive here as loopback
    and are refused. A check against the literal text would pass every one.

    `not address.is_global` is the final clause because the six named
    properties do not cover everything IANA marks unroutable. The gap that
    prompted it is `100.64.0.0/10`, RFC 6598 shared address space: `ipaddress`
    reports it as neither private nor reserved, and cloud providers put
    internal service endpoints in it. The named clauses stay because
    `is_global` does not subsume them either -- `224.0.0.1` is multicast and
    globally scoped at once.
    """
    if not host:
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return True
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            return True
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
            or not address.is_global
        ):
            return True
    return False


def _check_url_status(
    url: str, timeout: int = 5, allow_private_hosts: bool = False
) -> int | None:
    """Checks the status of a URL using a HEAD request.

    Returns None for anything that is not a checkable http(s) URL, and None
    for a private address unless `allow_private_hosts` is set - a metric that
    follows addresses out of a data file must not be usable to probe the
    network it happens to be running inside.
    """
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return None  # Not a checkable URL
    if not allow_private_hosts and _is_private_host(urlparse(url).hostname or ""):
        logger.warning(
            "Refusing to check %r: it resolves to a private or loopback "
            "address. Set allow_private_hosts=true if that is intended.",
            url,
        )
        return None
    try:
        import requests  # type: ignore[import-untyped]

        response = requests.head(
            url,
            timeout=timeout,
            # Redirects were followed, which let one public URL in the data
            # forward the request to an internal address that the check above
            # would otherwise have refused.
            allow_redirects=False,
            headers={"User-Agent": "HeldToSpecLinkChecker/1.0"},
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


@register(
    description=(
        "Percentage (0-100) of URLs in a column that answer HTTP 200. Makes "
        "outbound network requests; disabled unless allow_network is set."
    ),
    parameters={
        "allow_network": {
            "type": bool,
            "required": False,
            "default": False,
            "description": (
                "Must be true for this metric to run. It opens connections to "
                "addresses taken from the data being validated."
            ),
        },
        "allow_private_hosts": {
            "type": bool,
            "required": False,
            "default": False,
            "description": (
                "Permit URLs resolving to loopback, link-local or private "
                "addresses. Off by default."
            ),
        },
        "max_urls": {
            "type": int,
            "required": False,
            "default": DEFAULT_MAX_URLS,
            "description": (
                "Cap on how many URLs one run will check. details['total_count'] "
                "reports how many there were."
            ),
        },
        "timeout": {
            "type": int,
            "required": False,
            "default": 5,
            "description": "Per-request timeout in seconds.",
        },
    },
)
class ResearchSourceUrlValidity:
    """Percentage of URLs in a column that answer HTTP 200. Higher is better (``min:``).

    **This metric makes outbound network requests, to addresses that come out
    of the data being validated**, and it used to do so by default. A run over
    an untrusted file could be pointed at anything reachable from wherever
    heldtospec happens to be running - a cloud instance-metadata endpoint, an
    internal admin service - and `allow_redirects=True` meant one public URL
    could forward the request somewhere private. It was also unbounded and
    sequential: 10,000 rows at the five-second timeout is over thirteen hours,
    and the same data gave a different answer depending on the network.

    So: `allow_network` must be set for it to run at all, redirects are not
    followed, addresses resolving to loopback / link-local / private ranges are
    refused unless `allow_private_hosts` is set, and at most `max_urls` are
    checked per run, with `details['total_count']` and
    `details['truncated']` saying how many there were.

    The value is a percentage of the URLs actually **checked**. Malformed and
    refused URLs are not checked and do not count either way;
    `details['skipped_count']` reports them.

    An empty column returns 100.0 - vacuously valid - so this metric alone will
    not tell you the column is empty. `row_count` will.
    """

    name = "research_source_url_validity"

    def __call__(
        self,
        sources_lf: pl.LazyFrame,
        allow_network: bool = False,
        allow_private_hosts: bool = False,
        max_urls: int = DEFAULT_MAX_URLS,
        timeout: int = 5,
    ) -> MetricResult:
        if not allow_network:
            return MetricResult(
                value=None,
                error=(
                    "research_source_url_validity makes outbound HTTP requests to "
                    "addresses taken from your data, so it does not run unless "
                    "allow_network is set. Add `allow_network: true` to the "
                    "metric's parameters to enable it."
                ),
            )

        schema_names = sources_lf.collect_schema().names()
        if not schema_names:
            return MetricResult(
                value=100.0,
                details={
                    "checked_count": 0,
                    "valid_count": 0,
                    "invalid_count": 0,
                    "skipped_count": 0,
                    "total_count": 0,
                    "truncated": False,
                    "percent_valid": 100.0,
                    "error_codes": {},
                },
            )

        url_col_name = schema_names[0]  # Default to the first column
        if "sources" in schema_names:  # Prefer "sources" if it exists
            url_col_name = "sources"

        try:
            # Attempt to explode. If it's not a list col, this might be an issue.
            processed_sources = (
                # Empty lists historically produce a null row; retain that
                # behavior explicitly before filtering null URLs below.
                sources_lf.explode(url_col_name, empty_as_null=True)
                .filter(pl.col(url_col_name).is_not_null())
                .collect()
            )
        except PolarsError as e:
            # If explode fails (e.g. not a list column), assume one URL per row.
            logger.warning(
                f"Could not explode column '{url_col_name}' for URL validity check (error: {e}). Assuming one URL per row."
            )
            processed_sources = sources_lf.filter(
                pl.col(url_col_name).is_not_null()
            ).collect()

        source_urls_series = processed_sources.get_column(url_col_name)

        total_count = len(source_urls_series)
        truncated = total_count > max_urls
        if truncated:
            logger.warning(
                "research_source_url_validity: checking %d of %d URLs "
                "(max_urls=%d). The value is a percentage of those checked.",
                max_urls,
                total_count,
                max_urls,
            )
            source_urls_series = source_urls_series.head(max_urls)

        checked_count = 0
        skipped_count = 0
        valid_count = 0
        error_codes: dict[int, int] = {}

        for url_val in source_urls_series:
            status = _check_url_status(
                str(url_val), timeout=timeout, allow_private_hosts=allow_private_hosts
            )
            if status is None:
                # Malformed, or refused as private. Not checked, so it does not
                # count towards the percentage in either direction.
                skipped_count += 1
                continue
            checked_count += 1
            if status == 200:
                valid_count += 1
            else:
                error_codes[status] = error_codes.get(status, 0) + 1

        if checked_count == 0 and skipped_count > 0:
            # Every URL was malformed or refused. Reporting 100.0 here would
            # say "all sources valid" about a column where nothing could be
            # checked at all; None is the honest answer, and since Finding 200
            # a threshold attached to it is reported as unevaluated.
            return MetricResult(
                value=None,
                error=(
                    f"None of the {skipped_count} value(s) could be checked: "
                    "they were malformed URLs, or refused as private "
                    "addresses (see allow_private_hosts)."
                ),
                details={
                    "checked_count": 0,
                    "valid_count": 0,
                    "invalid_count": 0,
                    "skipped_count": skipped_count,
                    "total_count": total_count,
                    "truncated": truncated,
                    "percent_valid": None,
                    "error_codes": {},
                },
            )

        percent_valid = (
            (valid_count / checked_count) * 100.0 if checked_count > 0 else 100.0
        )
        invalid_count = checked_count - valid_count

        return MetricResult(
            value=round(percent_valid, 2),
            details={
                "checked_count": checked_count,
                "valid_count": valid_count,
                "invalid_count": invalid_count,
                "skipped_count": skipped_count,
                "total_count": total_count,
                "truncated": truncated,
                "percent_valid": round(percent_valid, 2),
                "error_codes": error_codes,
            },
        )


class _DeprecatedResearchSourceUrlValidity(ResearchSourceUrlValidity):
    """The old CamelCase registration, kept so existing configs keep loading.

    It was the only non-snake_case metric name among the eighty-two, so a
    config had to write `ResearchSourceUrlValidity` where everything else is
    snake_case. Removing it outright would have been a silent break for anyone
    using it, which is the failure mode this audit keeps finding, so the name
    still resolves and says what to change it to.
    """

    name = "ResearchSourceUrlValidity"

    def __call__(self, *args: Any, **kwargs: Any) -> MetricResult:
        logger.warning(
            "Metric 'ResearchSourceUrlValidity' is deprecated; it is now "
            "'research_source_url_validity'. The old name still works."
        )
        return super().__call__(*args, **kwargs)


register(
    _DeprecatedResearchSourceUrlValidity,
)


@register
class ResearchSourceHallucinationProxy:
    """(EXPERIMENTAL) Percentage of citation strings matching a plausibility heuristic.

    **No LLM is involved.** The docstring used to read "Uses an LLM to check if
    citation strings seem plausible" and the metric logged a warning naming
    `OPENAI_API_KEY`, while the implementation is::

        len(citation) > 10 and ("Journal" or "Conf" or "Vol" or any digit)

    A metric that reports a confident percentage under the word "hallucination"
    while running a four-token substring check is worse than one that reports
    nothing, so the claim is now stated as what it is. The name is kept because
    it is a registered public metric; the shape of the answer has not changed.

    The percentage is over **distinct** citation strings - the column is
    de-duplicated first - not over rows, so a citation repeated a thousand
    times counts once. Higher is better (``min:``); an empty column returns
    100.0, vacuously.
    """

    name = "research_source_hallucination_proxy"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        logger.warning(
            "Metric '%s' is a placeholder heuristic, not an LLM check: it "
            "looks for a length over 10 and one of 'Journal', 'Conf', 'Vol' "
            "or a digit. Do not read its output as hallucination detection.",
            self.name,
        )
        schema_names = df.collect_schema().names()
        if not schema_names:
            return MetricResult(value=None)
        col_name = schema_names[0]  # Expects column of citation strings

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
                    "percent_plausible": 100.0,  # vacuously plausible
                    "checked_count": 0,
                    "count": 0,
                    "plausible_count": 0,
                    "basis": "distinct_citations",
                },
            )

        plausible_count = 0
        checked_count = 0
        for cit in citations:
            if not isinstance(cit, str):
                continue
            checked_count += 1
            if len(cit) > 10 and (
                "Journal" in cit
                or "Conf" in cit
                or "Vol" in cit
                or any(char.isdigit() for char in cit)
            ):
                plausible_count += 1

        if checked_count == 0:
            # The column held values and none of them were strings, so nothing
            # was examined. That is not the documented empty-column case above:
            # there really was data, and this metric could not read it.
            #
            # Reporting 100.0 here says "every source looks plausible" about a
            # column containing no sources, and 100.0 passes the `min:` gate the
            # metric is designed for. Every sibling string metric -
            # email_format, url_format, uuid_format, phone_format,
            # json_parseable - returns None on the same input, which skips the
            # threshold with a warning rather than satisfying it.
            return MetricResult(
                value=None,
                error=(
                    f"{self.name} found no text to check in a column of "
                    f"{len(citations)} value(s); it expects citation strings."
                ),
                details={
                    "checked_count": 0,
                    "count": 0,
                    "plausible_count": 0,
                    "basis": "distinct_citations",
                },
            )

        percent_plausible = (plausible_count / checked_count) * 100.0

        return MetricResult(
            value=round(percent_plausible, 2),
            details={
                "percent_plausible": round(percent_plausible, 2),
                "checked_count": checked_count,
                "count": checked_count,
                "plausible_count": plausible_count,
                "basis": "distinct_citations",
            },
        )
