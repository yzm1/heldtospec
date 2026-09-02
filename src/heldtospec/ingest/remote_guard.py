"""Pre-flight checks on a remote source before its bytes are parsed.

Two problems, one metadata call.

**A fetch that returns a login page is parsed as data.** An HTTP source whose
credentials expired, or that sits behind a captive portal, answers with HTML
and a 200. Polars reads that as CSV without complaining: the run produces a
frame of zero rows whose single column name is the HTML. Downstream that
becomes either a green build over no data, or a `row_count` violation that
blames the data for what was actually a failed fetch. Nothing in the output
says the file was never retrieved.

**A remote read has no size ceiling.** A path typed one character wrong can
pull an arbitrarily large object before anything notices.

Both are answered by asking the filesystem what it has before reading it.
`fsspec` exposes `info()` uniformly across `s3://`, `gs://`, `abfs://` and
`http(s)://`, so this is one metadata call rather than a per-protocol client.

What this is not
----------------
The size check is a guard against accidents, not against a hostile server. A
server chooses the `Content-Length` it reports, may omit it entirely under
chunked encoding, and can serve different bytes to the second request than it
described in the first. Treating it as a security boundary would be wrong;
treating it as a way to catch a mistyped path before it costs an hour is
right, and that is what it is documented as.

The content-type check is deliberately narrow for the same reason. Servers
label CSV as `text/plain` and `application/octet-stream` constantly, and
rejecting those would break far more working configurations than it protects.
Only HTML and XHTML are refused, and only when the source is expected to hold
tabular or structured data -- a combination that is essentially always an
error page rather than a deliberate choice.
"""

import os
import time
from typing import Any

from ..errors import RemoteSourceError
from ..log import logger

#: Refused when a data file was expected. A server that means to send HTML
#: where a `.csv` was asked for is answering something other than the request.
_HTML_CONTENT_TYPES = frozenset(
    {"text/html", "application/xhtml+xml", "application/xhtml"}
)

#: Excluded from the check because an HTML body is a legitimate answer for
#: them: an XHTML document is valid XML, and `application/xhtml+xml` is one of
#: the content types above.
_HTML_SHAPED_EXTENSIONS = frozenset({".xml"})


def _guarded_extensions() -> frozenset[str]:
    """Every loadable extension for which an HTML body is the wrong answer.

    Derived from the loader registry rather than listed by hand, which is what
    the hand-written version got wrong: it named `.parquet`, `.tsv` and
    `.arrow` but not their alias spellings `.pq`, `.parq`, `.tab` and `.ipc`,
    so the same file refused a captive-portal login page or accepted it
    depending only on how the URL spelled the extension. It also covered none
    of `.yaml`, `.yml`, `.toml`, `.sqlite`, `.db`, `.duckdb`, `.delta` or
    `.iceberg`, and did name `.orc`, which no loader handles.

    Imported inside the function because `ingest.plugins` imports this module
    and `loaders.list_supported_extensions` unions the plugin registry, so a
    module-level import would close the cycle. Not cached: a plugin registering
    a loader later should be covered from that moment.
    """
    from .loaders import list_supported_extensions

    normalised = {
        extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        for extension in list_supported_extensions()
    }
    return frozenset(normalised - _HTML_SHAPED_EXTENSIONS)


#: Escape hatch, because a guard with no way past it gets removed rather than
#: configured. Set when a source genuinely serves HTML that a plugin parses.
_ALLOW_HTML_ENV = "HELDTOSPEC_ALLOW_HTML_SOURCE"

#: Byte ceiling for a single remote object. Unset means no ceiling, which is
#: the existing behaviour and stays the default: a limit that surprises people
#: by rejecting the file they meant to read is worse than no limit.
_MAX_BYTES_ENV = "HELDTOSPEC_MAX_REMOTE_BYTES"

#: Seconds allowed for the metadata call below. This has a default, unlike the
#: size ceiling, because the failure it prevents is a hang rather than a large
#: read: a server that accepts the connection and then says nothing blocks the
#: pre-flight forever, and `--timeout` cannot help -- it is a cooperative
#: checkpoint, reached only once the call returns.
_TIMEOUT_ENV = "HELDTOSPEC_REMOTE_TIMEOUT"
_DEFAULT_TIMEOUT_SECONDS = 30.0


def _configured_timeout() -> float:
    raw = os.environ.get(_TIMEOUT_ENV, "").strip()
    if not raw:
        return _DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        logger.warning(
            "%s=%r is not a number; using the %.0fs default.",
            _TIMEOUT_ENV,
            raw,
            _DEFAULT_TIMEOUT_SECONDS,
        )
        return _DEFAULT_TIMEOUT_SECONDS
    if value <= 0:
        # Zero or negative would mean "no deadline", which is the state this
        # exists to end. Say so rather than silently restoring the hang.
        logger.warning(
            "%s=%r is not positive; using the %.0fs default.",
            _TIMEOUT_ENV,
            raw,
            _DEFAULT_TIMEOUT_SECONDS,
        )
        return _DEFAULT_TIMEOUT_SECONDS
    return value


def _filesystem_options(path: str, seconds: float) -> dict[str, Any]:
    """Per-protocol options that put a deadline on the metadata call.

    Only HTTP is handled. `s3fs` and `gcsfs` already apply their own connect
    and read timeouts and retry policies, and overriding those from here would
    quietly replace a tuned default with a guess. The point of this function is
    the protocol that has no deadline at all.
    """
    if path.startswith(("http://", "https://")):
        try:
            import aiohttp
        except ImportError:  # pragma: no cover - fsspec needs it for http
            return {}
        return {"client_kwargs": {"timeout": aiohttp.ClientTimeout(total=seconds)}}
    return {}


def _configured_max_bytes() -> int | None:
    raw = os.environ.get(_MAX_BYTES_ENV, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        logger.warning(
            "%s=%r is not an integer; no remote size limit is being applied.",
            _MAX_BYTES_ENV,
            raw,
        )
        return None
    if value <= 0:
        logger.warning(
            "%s=%r is not positive; no remote size limit is being applied.",
            _MAX_BYTES_ENV,
            raw,
        )
        return None
    return value


def _human(size: int) -> str:
    step = 1024.0
    amount = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < step or unit == "TiB":
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= step
    return f"{size} B"  # pragma: no cover - the loop always returns


class _RemoteStalled(RemoteSourceError):
    """The server did not answer the metadata call within its deadline."""


def _remote_info(path: str, seconds: float) -> dict[str, Any] | None:
    """Metadata for a remote object, or None when it cannot be obtained.

    Failures here are non-fatal on purpose, with one exception. This runs
    *before* the real read, and the real read produces the error a user can
    act on, so a missing optional dependency, an unsupported protocol or a
    permission quirk must fall through rather than become the thing that
    breaks a working setup.

    Running out of time is different, and has to be told apart from the rest
    even though `fsspec` reports every one of them as `FileNotFoundError` --
    a timeout, a refused connection and a genuine 404 arrive as the same
    type. What separates them is the clock: a refused connection returns
    immediately, and only a server that accepted the connection and then said
    nothing takes the whole deadline.

    The check applies only where a deadline was actually set, which today is
    HTTP alone. On a protocol given no deadline, exceeding `seconds` means the
    call was slow rather than that it timed out -- Azure's credential chain
    takes over 30 seconds to exhaust itself before reporting an ordinary auth
    failure, and reading that as a stall replaces a clear "403" with a wrong
    diagnosis.

    That distinction matters because of what follows. Polars reads through
    `object_store`, which silently ignores unknown `storage_options` keys --
    `timeout`, `connect_timeout` and a deliberately invented key all produce
    the same error, so there is no way to put a deadline on the read itself.
    Falling through after a stall would therefore hand a known-unresponsive
    server to a read that cannot be interrupted. Failing here turns an
    unbounded hang into a clear error at roughly twice the deadline.
    """
    try:
        import fsspec
    except ImportError:
        logger.debug("fsspec is not installed; skipping remote pre-flight for %s", path)
        return None

    options = _filesystem_options(path, seconds)
    started = time.monotonic()
    try:
        fs, resolved = fsspec.core.url_to_fs(path, **options)
        info = fs.info(resolved)
    except Exception as exc:
        elapsed = time.monotonic() - started
        # Only where a deadline was actually imposed. Elsewhere "took longer
        # than `seconds`" means the call was slow, not that it timed out --
        # Azure's credential chain takes over 30s to exhaust itself before
        # reporting a perfectly ordinary auth failure, and calling that a
        # stall turns a clear "403" into a wrong diagnosis.
        if options and elapsed >= seconds:
            raise _RemoteStalled(
                f"{path} did not respond within {seconds:g}s. The read that "
                "would follow cannot be given a deadline -- Polars reads "
                "through object_store, which ignores timeout options -- so it "
                f"would hang rather than fail. Raise {_TIMEOUT_ENV} if the "
                "source is merely slow."
            ) from exc
        logger.debug("Remote pre-flight for %s could not read metadata: %s", path, exc)
        return None
    return info if isinstance(info, dict) else None


def check_remote_source(path: str, extension: str) -> None:
    """Refuse an obviously wrong remote source before parsing its bytes.

    Args:
        path: The remote URL about to be read.
        extension: The source's file extension, lowercased and dot-prefixed.

    Raises:
        RemoteSourceError: The object is HTML where data was expected, or is
            larger than ``HELDTOSPEC_MAX_REMOTE_BYTES``.
    """
    # Nothing to ask, on protocols where asking is expensive.
    #
    # The metadata call answers three questions: is this HTML where data was
    # expected, did the server stall, and is the object over a byte ceiling.
    # The first two are HTTP's alone -- object storage does not serve login
    # pages, and the stall deadline is only imposed on HTTP because s3fs and
    # gcsfs bring their own. So for `s3://`, `gs://` and `abfs://` with no
    # ceiling configured, the call can only return an answer nothing reads.
    #
    # It is not free. Measured on this pre-flight alone, with no credentials
    # present: abfs 85.10s, gs 24.24s, s3 0.14s. Azure and GCS walk their
    # whole credential chain before failing, so the guard added exactly the
    # kind of delay it exists to prevent -- and paid it before the real read
    # did the same work again.
    if not path.startswith(("http://", "https://")) and _configured_max_bytes() is None:
        logger.debug(
            "Remote pre-flight skipped for %s: nothing to check on this protocol "
            "without a size ceiling.",
            path,
        )
        return

    info = _remote_info(path, _configured_timeout())
    if info is None:
        return

    content_type = str(info.get("mimetype") or "").split(";")[0].strip().lower()
    if (
        content_type in _HTML_CONTENT_TYPES
        and extension in _guarded_extensions()
        and not os.environ.get(_ALLOW_HTML_ENV)
    ):
        raise RemoteSourceError(
            f"{path} returned {content_type} where a {extension} file was expected. "
            "This is usually an authentication or error page answering with 200: "
            "the bytes parse as data, and a login page read as CSV yields a frame "
            "of zero rows whose column name is the HTML. Check the URL and any "
            f"credentials. Set {_ALLOW_HTML_ENV}=1 if this source really is HTML."
        )

    limit = _configured_max_bytes()
    size = info.get("size")
    if limit is not None and isinstance(size, int) and size > limit:
        raise RemoteSourceError(
            f"{path} is {_human(size)}, over the {_human(limit)} limit set by "
            f"{_MAX_BYTES_ENV}. Raise or unset it to read this source."
        )
