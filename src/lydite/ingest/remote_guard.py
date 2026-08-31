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
from typing import Any

from ..errors import RemoteSourceError
from ..log import logger

#: Refused when a data file was expected. A server that means to send HTML
#: where a `.csv` was asked for is answering something other than the request.
_HTML_CONTENT_TYPES = frozenset(
    {"text/html", "application/xhtml+xml", "application/xhtml"}
)

#: Extensions whose content is never legitimately an HTML document. `.html`
#: and `.xml` sources are excluded for the obvious reason.
_DATA_EXTENSIONS = frozenset(
    {
        ".csv",
        ".tsv",
        ".json",
        ".jsonl",
        ".ndjson",
        ".parquet",
        ".avro",
        ".arrow",
        ".feather",
        ".orc",
        ".xlsx",
        ".xls",
    }
)

#: Escape hatch, because a guard with no way past it gets removed rather than
#: configured. Set when a source genuinely serves HTML that a plugin parses.
_ALLOW_HTML_ENV = "LYDITE_ALLOW_HTML_SOURCE"

#: Byte ceiling for a single remote object. Unset means no ceiling, which is
#: the existing behaviour and stays the default: a limit that surprises people
#: by rejecting the file they meant to read is worse than no limit.
_MAX_BYTES_ENV = "LYDITE_MAX_REMOTE_BYTES"

#: Seconds allowed for the metadata call below. This has a default, unlike the
#: size ceiling, because the failure it prevents is a hang rather than a large
#: read: a server that accepts the connection and then says nothing blocks the
#: pre-flight forever, and `--timeout` cannot help -- it is a cooperative
#: checkpoint, reached only once the call returns.
_TIMEOUT_ENV = "LYDITE_REMOTE_TIMEOUT"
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


def _remote_info(path: str) -> dict[str, Any] | None:
    """Metadata for a remote object, or None when it cannot be obtained.

    Every failure here is non-fatal on purpose. This runs *before* the real
    read, and the real read produces the error a user can act on. Turning a
    missing optional dependency, an unsupported protocol or a permission
    quirk in `info()` into a hard failure would make the guard the thing that
    breaks working setups, which is how guards get deleted.
    """
    try:
        import fsspec
    except ImportError:
        logger.debug("fsspec is not installed; skipping remote pre-flight for %s", path)
        return None

    seconds = _configured_timeout()
    try:
        fs, resolved = fsspec.core.url_to_fs(path, **_filesystem_options(path, seconds))
        info = fs.info(resolved)
    except Exception as exc:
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
            larger than ``LYDITE_MAX_REMOTE_BYTES``.
    """
    info = _remote_info(path)
    if info is None:
        return

    content_type = str(info.get("mimetype") or "").split(";")[0].strip().lower()
    if (
        content_type in _HTML_CONTENT_TYPES
        and extension in _DATA_EXTENSIONS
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
