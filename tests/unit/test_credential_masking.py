"""Credential masking must not leak secrets into logs or error details.

`_mask_credentials` is used by DatabaseConnectionError (which puts the
connection string into error details) and as the fallback for Slack/Teams
webhook URLs. Several common credential forms passed through it untouched:

- `token=`, `api_key=`, `apikey=`, `access_key=` - unhandled entirely.
- `AccountKey=` / `SharedAccessKey=` - the form Azure storage connection
  strings use, and heldtospec ships an `azure` extra.
- URL passwords containing `@` were only partly masked, because the pattern
  matched `[^@]+` and stopped at the first `@`:
  `mysql://admin:p@ssw0rd@host/db` -> `admin:****@ssw0rd@host/db`.
- Teams webhook URLs on the classic `outlook.office.com` domain were logged in
  full; only the newer `*.webhook.office.com` form was guarded.
"""

import pytest

from heldtospec.errors import _mask_credentials

SECRET = "sUp3rS3cr3tV4lue"


@pytest.mark.parametrize(
    "connection_string",
    [
        f"postgresql://user:{SECRET}@host/db",
        f"mysql://admin:{SECRET}@host:3306/db",
        f"Server=x;Password={SECRET};",
        f"Server=x;pwd={SECRET};",
        f"secret={SECRET}",
        f"token={SECRET}",
        f"api_key={SECRET}",
        f"apikey={SECRET}",
        f"access_key={SECRET}",
        f"DefaultEndpointsProtocol=https;AccountName=acct;AccountKey={SECRET};",
        f"SharedAccessKey={SECRET}",
        f"Password = {SECRET};",  # spaces around =
        f"PASSWORD={SECRET}",  # case-insensitive
    ],
)
def test_secret_never_survives_masking(connection_string):
    assert SECRET not in _mask_credentials(connection_string)


def test_password_containing_at_sign_is_fully_masked():
    """`@` is legal in a password; the old pattern stopped at the first one."""
    masked = _mask_credentials("mysql://admin:p@ssw0rd@host/db")
    assert "ssw0rd" not in masked, f"partial password leaked: {masked}"
    assert "****" in masked


def test_non_credential_parts_are_preserved():
    """Masking must stay useful for debugging - keep host/user/db visible."""
    masked = _mask_credentials(f"postgresql://myuser:{SECRET}@dbhost:5432/mydb")
    assert "myuser" in masked
    assert "dbhost" in masked
    assert "mydb" in masked


def test_connection_string_without_credentials_is_unchanged():
    plain = "postgresql://user@host:5432/db"
    assert _mask_credentials(plain) == plain


def test_empty_string_is_safe():
    assert _mask_credentials("") == ""


@pytest.mark.parametrize(
    "url",
    [
        "https://outlook.office.com/webhook/abc/IncomingWebhook/SECRETTOKEN",
        "https://tenant.webhook.office.com/webhookb2/abc/IncomingWebhook/SECRETTOKEN",
    ],
)
def test_teams_webhook_urls_are_masked(url):
    """Both Teams webhook domains are live, and the URL *is* the credential."""
    from heldtospec.output.teams import _mask_webhook_url

    assert "SECRETTOKEN" not in _mask_webhook_url(url)


def test_slack_webhook_url_is_masked():
    from heldtospec.output.slack import _mask_webhook_url

    url = "https://hooks.slack.com/services/T000/B000/SECRETTOKEN"
    assert "SECRETTOKEN" not in _mask_webhook_url(url)


def test_database_connection_error_masks_its_connection_string():
    """The error detail path is how a real credential would reach a log."""
    from heldtospec.errors import DatabaseConnectionError

    err = DatabaseConnectionError(
        "could not connect",
        connection_string=f"postgresql://user:{SECRET}@host/db",
    )
    assert SECRET not in str(err)
    assert SECRET not in repr(err)
    assert SECRET not in str(getattr(err, "details", ""))
