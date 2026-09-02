"""`--show-resolved` prints the whole config, so it must not print credentials.

It dumped the resolved `RootConfig` verbatim:

    connection_uri: postgres://u:PWDLEAK123@h/db
    webhook_url: https://hooks.slack.com/services/T00/B00/XXXXSECRET

while the run log, `--plan` and the `--store-results` history database all
masked the same values. `--redact-secrets` did not help either - the flag never
reached this path.

Two gaps met here. The dump called no redactor at all; and `webhook_url` was
absent from the redacted key names, because `URI_PASSWORD_PATTERN` matches
`user:pass@host` and an incoming-webhook URL carries its secret in the *path*.
The output plugins each mask their own webhook for logging, so a generic config
dump reached neither protection.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_PASSWORD = "PWDLEAK123"
SLACK_TOKEN = "XXXXSECRETTOKEN99"


@pytest.fixture
def config_with_secrets(tmp_path):
    import polars as pl

    data = tmp_path / "d.parquet"
    pl.DataFrame({"a": [1, 2]}).write_parquet(data)
    config = tmp_path / "c.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {data}}}]
  - name: db
    files:
      - alias: b
        connection_uri: "postgres://u:{DB_PASSWORD}@h/db"
        query: "select 1"
validate:
  - {{name: t, dataset: s, scope: table, checks: [row_count]}}
outputs:
  - {{type: slack, webhook_url: "https://hooks.slack.com/services/T00/B00/{SLACK_TOKEN}"}}
""",
        encoding="utf-8",
    )
    return config


def _show_resolved(config, *flags) -> str:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(config),
            "--show-resolved",
            *flags,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=200,
    )
    return result.stdout + result.stderr


@pytest.mark.parametrize("secret", [DB_PASSWORD, SLACK_TOKEN])
def test_secrets_are_not_printed_by_default(config_with_secrets, secret):
    assert secret not in _show_resolved(config_with_secrets)


@pytest.mark.parametrize("secret", [DB_PASSWORD, SLACK_TOKEN])
def test_secrets_are_not_printed_when_redaction_is_asked_for(
    config_with_secrets, secret
):
    assert secret not in _show_resolved(config_with_secrets, "--redact-secrets")


def test_the_documented_opt_out_still_works(config_with_secrets):
    """`--no-redact-secrets` is documented for controlled environments. Reading
    the wrong argparse dest would redact unconditionally - safe, but silently
    ignoring the flag."""
    assert DB_PASSWORD in _show_resolved(config_with_secrets, "--no-redact-secrets")


def test_the_dump_is_still_useful(config_with_secrets):
    """Guard against over-redaction: the point of the command is to show the
    resolved structure, and the host survives so a wrong URI is still
    diagnosable."""
    output = _show_resolved(config_with_secrets)
    # Canonical field names, not the input aliases: the dump shows the config
    # *after* resolution, so `checks:` appears as `default_metrics:`. Asserting
    # the input spelling would have failed for a reason that has nothing to do
    # with redaction.
    for expected in ("data_sources:", "analysis_tasks:", "scope:", "default_metrics:"):
        assert expected in output, expected
    # The host survives so a wrong URI is still diagnosable - only the password
    # is masked.
    assert "postgres://u:[REDACTED]@h/db" in output
