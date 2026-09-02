"""A failed webhook must not print the token that is the whole credential.

For a Slack, Teams or generic webhook the secret IS the URL path -- anyone
holding it can post. An unreachable endpoint produced:

    ERROR Webhook failed: HTTPSConnectionPool(host='127.0.0.1', port=9):
    Max retries exceeded with url: /hook/<token>

in the log, and for most open-source projects CI logs are public.

Each of the three plugins had a guard and each was inadequate against this
message shape, because urllib3 reports the host and the path separately and
prints only the path:

  * webhook and teams replaced the *whole* URL, which never appears
  * slack tested `str(e).startswith("http")`, which is false: the message
    starts with "HTTPSConnectionPool", capital HTTPS
  * teams' outer handler had no redaction at all

They now share `errors.redact_url_in_message`, which removes the whole URL
and then the path on its own.
"""

import subprocess
import sys

import polars as pl
import pytest

TOKEN = "T0PSECRET99TOKEN"
UNREACHABLE = f"https://127.0.0.1:9/hook/{TOKEN}"

CONFIG = """version: "0.2"
sources:
  - name: main
    files:
      - alias: main
        path: {path}
validate:
  - name: t
    dataset: main
    scope: table
    checks: [row_count]
outputs:
  - type: {kind}
    {key}: "{url}"
"""


@pytest.fixture
def data(tmp_path):
    pl.DataFrame({"v": range(10)}).write_csv(tmp_path / "d.csv")
    return tmp_path


@pytest.mark.parametrize(
    ("kind", "key"),
    [("webhook", "url"), ("slack", "webhook_url"), ("teams", "webhook_url")],
)
def test_an_unreachable_endpoint_does_not_print_the_token(data, kind, key):
    config = data / f"{kind}.yaml"
    config.write_text(
        CONFIG.format(path=data / "d.csv", kind=kind, key=key, url=UNREACHABLE)
    )

    result = subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(config)],
        capture_output=True,
        text=True,
        timeout=600,
    )

    combined = result.stdout + result.stderr
    assert TOKEN not in combined, combined[-900:]
    # And the failure is still reported -- silence would be its own defect.
    assert kind in combined.lower() or "webhook" in combined.lower()


@pytest.mark.parametrize(
    ("kind", "key"),
    [("webhook", "url"), ("slack", "webhook_url"), ("teams", "webhook_url")],
)
def test_the_probe_would_notice_a_leak(data, kind, key):
    """Guard: the token has to be somewhere for its absence to mean anything."""
    config = data / f"{kind}.yaml"
    config.write_text(
        CONFIG.format(path=data / "d.csv", kind=kind, key=key, url=UNREACHABLE)
    )

    assert TOKEN in config.read_text()


def test_the_shared_redactor_removes_a_path_only_mention():
    from heldtospec.errors import redact_url_in_message

    message = (
        "HTTPSConnectionPool(host='127.0.0.1', port=9): Max retries exceeded "
        f"with url: /hook/{TOKEN} (Caused by NewConnectionError(...))"
    )

    redacted = redact_url_in_message(message, UNREACHABLE)

    assert TOKEN not in redacted
    assert "HTTPSConnectionPool" in redacted, "the diagnosis must survive"


def test_an_empty_url_leaves_the_message_alone():
    """`"abc".replace("", x)` inserts x between every character.

    The plugins bind `webhook_url = ""` before their try block so the handler
    can redact even when resolving the URL is what failed. Without a guard the
    redactor then shredded every message it touched, and
    "Teams output requires 'webhook_url' in config" came back as
    "<redacted>T<redacted>e..." -- destroying the diagnosis in the one case
    where there was no secret to protect.
    """
    from heldtospec.errors import redact_url_in_message

    message = "Teams output requires 'webhook_url' in config"

    assert redact_url_in_message(message, "") == message
