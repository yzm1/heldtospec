"""No output may write a credential it was configured with.

`docs/ROADMAP.md` recorded this as done -- "passwords, webhook URLs and
connection strings verified redacted across `--show-resolved`, `--plan`, logs
at DEBUG, all seven output formats and failure paths". That audit was real
but it was prose, and prose does not fail a build. Two things had drifted by
the time this was written: there are eleven registered outputs, not seven,
and nothing re-checked any of them.

This is the enforced version. It enumerates the registry rather than naming
formats, so an output added later is covered without anyone remembering to
add it -- the same reason the `file_mode` sweep is written that way, which is
how `prometheus` was caught ignoring that option entirely.

Two secrets are planted, because they leak by different routes: a password
inside a connection URI, which reaches an output through the resolved config,
and the destination credential of the output itself -- a Slack webhook URL is
the whole credential, and an error mentioning the URL it failed to reach is
the natural thing to write.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.config.models import DatabaseSource, DataSourceDefinition, RootConfig
from heldtospec.output import output_registry

DB_PASSWORD = "sUp3rS3cr3tP4ss"  # noqa: S105  # nosec B105 - synthetic fixture
WEBHOOK_SECRET = "T00KEN000SECRET"  # noqa: S105  # nosec B105 - synthetic fixture

#: Config keys each output needs to do anything, with the secret embedded
#: where a real deployment would put one.
DESTINATIONS: dict[str, dict[str, object]] = {
    "slack": {"webhook_url": f"https://hooks.slack.com/services/{WEBHOOK_SECRET}"},
    "teams": {"webhook_url": f"https://outlook.office.com/webhook/{WEBHOOK_SECRET}"},
    "webhook": {"url": f"https://example.invalid/hook/{WEBHOOK_SECRET}"},
    "email": {
        "smtp_host": "smtp.example.invalid",
        "smtp_port": 587,
        "smtp_password": WEBHOOK_SECRET,
        "from_address": "a@example.invalid",
        "to_addresses": ["b@example.invalid"],
    },
    "s3": {"bucket": "b", "key": "k.csv"},
    # A PushGateway URL may carry basic auth, which `prometheus.py` masks --
    # and nothing checked that it does, because this dict is what the
    # destination-credential test iterates and prometheus was not in it.
    "prometheus": {"push_gateway": f"http://user:{WEBHOOK_SECRET}@gw.invalid:9091"},
}

#: Outputs with no destination of their own: they write to `path` or to stdout,
#: so there is no credential for them to echo. Named rather than inferred, so
#: that adding an output forces a decision about which group it is in --
#: `_every_destination_is_accounted_for` below fails until it is listed here or
#: in DESTINATIONS.
NO_DESTINATION_CREDENTIAL = frozenset({"csv", "json", "junit", "parquet", "stdout"})


def _result_carrying_a_secret() -> ValidationResult:
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="s",
                files=[
                    DatabaseSource(
                        alias="db",
                        connection_uri=f"postgresql://user:{DB_PASSWORD}@host/db",
                        query="select 1",
                    )
                ],
            )
        ],
        analysis_tasks=[],
    )
    return ValidationResult(
        results=pl.DataFrame(
            {
                "task_name": ["t"],
                "metric": ["row_count"],
                "column": [None],
                "value": [3.0],
            }
        ),
        violations=[{"metric": "row_count", "column": None, "value": 3.0}],
        config=config,
    )


def _every_output() -> list[str]:
    names = sorted(output_registry.list_available())
    assert len(names) >= 10, f"registry looks wrong: {names}"
    return names


@pytest.mark.parametrize("name", _every_output())
def test_the_output_does_not_write_the_database_password(
    name, tmp_path, capsys, caplog
):
    """A password in the resolved config must not reach any destination."""
    target = tmp_path / f"{name}.out"
    config: dict[str, object] = {"path": str(target), **DESTINATIONS.get(name, {})}

    written: list[str] = []
    caplog.set_level(0)

    with (
        patch("heldtospec.output.slack.requests.post") as slack_post,
        patch("heldtospec.output.teams.requests.post") as teams_post,
        patch("heldtospec.output.plugins.requests.request") as webhook_request,
        patch("smtplib.SMTP") as smtp,
        patch("smtplib.SMTP_SSL") as smtp_ssl,
        patch("fsspec.filesystem") as fs,
    ):
        for mock in (slack_post, teams_post, webhook_request):
            mock.return_value = MagicMock(status_code=200, text="ok")
        try:
            output_registry.get(name)().write(_result_carrying_a_secret(), config)
        except Exception as error:  # noqa: BLE001 - a failure must not leak either
            written.append(str(error))

        for mock in (slack_post, teams_post, webhook_request, smtp, smtp_ssl, fs):
            written.append(repr(mock.call_args_list))

    if target.exists():
        written.append(target.read_text(errors="replace"))
    for candidate in tmp_path.iterdir():
        written.append(candidate.read_bytes().decode("utf-8", errors="replace"))
    captured = capsys.readouterr()
    written.extend((captured.out, captured.err))
    # Logs count. An output that logs the secret has leaked it just as surely
    # as one that writes it to a file, and this is where the email output put
    # it when redaction was disabled to check this test could fail at all.
    written.extend(record.getMessage() for record in caplog.records)

    haystack = "\n".join(written)
    assert DB_PASSWORD not in haystack, (
        f"output '{name}' wrote the database password from the resolved config"
    )


@pytest.mark.parametrize("name", sorted(DESTINATIONS))
def test_the_output_does_not_echo_its_own_destination_credential(
    name, tmp_path, capsys, caplog
):
    """A webhook URL is the whole credential; a failure must not print it.

    This is the direction that actually bit: a failed webhook logged the token
    it had just failed to authenticate with.
    """
    config: dict[str, object] = {
        "path": str(tmp_path / f"{name}.out"),
        **DESTINATIONS[name],
    }
    written: list[str] = []

    # The failure has to carry the URL, because that is what real failures do
    # and what redaction exists to strip. `requests` raises
    # "Max retries exceeded with url: /hook/<token>", so a mock raising a bare
    # "connection refused" tests nothing -- an earlier version of this test
    # passed with redaction disabled entirely for exactly that reason.
    def _realistic_failure(*args, **kwargs):
        # `requests.post(url, ...)` puts the URL first; `requests.request`
        # puts the method first. Picking `args[0]` blindly yielded "POST",
        # so the message carried no secret and the assertion held vacuously.
        candidates = [kwargs.get("url"), *args]
        target = next(
            (
                value
                for value in candidates
                if isinstance(value, str) and value.startswith("http")
            ),
            "",
        )
        raise OSError(f"Max retries exceeded with url: {target}")

    with (
        patch("heldtospec.output.slack.requests.post", side_effect=_realistic_failure),
        patch("heldtospec.output.teams.requests.post", side_effect=_realistic_failure),
        patch(
            "heldtospec.output.plugins.requests.request", side_effect=_realistic_failure
        ),
        # A real SMTP rejection quotes the server's response and does not
        # contain the password. Planting the secret in this message instead
        # would test whether a pattern-based redactor can recognise an opaque
        # token in free text, which nothing can; the email output already
        # masks what it logs. What matters here is that the *configured*
        # password does not reach the log by another route.
        patch(
            "smtplib.SMTP",
            side_effect=OSError("(535, b'5.7.8 Authentication credentials invalid')"),
        ),
        patch(
            "smtplib.SMTP_SSL",
            side_effect=OSError("(535, b'5.7.8 Authentication credentials invalid')"),
        ),
        patch("fsspec.filesystem", side_effect=OSError("no credentials")),
        # Without this the prometheus case was vacuous: nothing made the push
        # fail, so the branch that logs the gateway URL never ran and the
        # assertion held over an empty haystack. A real push failure repeats
        # the URL it could not reach, basic-auth credentials and all.
        patch(
            "heldtospec.output.prometheus.push_to_gateway",
            side_effect=_realistic_failure,
        ),
    ):
        try:
            output_registry.get(name)().write(_result_carrying_a_secret(), config)
        except Exception as error:  # noqa: BLE001 - the message is what is checked
            written.append(str(error))

    captured = capsys.readouterr()
    written.extend((captured.out, captured.err))
    written.extend(record.getMessage() for record in caplog.records)

    assert WEBHOOK_SECRET not in "\n".join(written), (
        f"output '{name}' echoed its own destination credential on failure"
    )


def test_every_destination_is_accounted_for():
    """The gap this file's own docstring assumed was closed.

    The database-password test enumerates the registry, so an output added
    later is covered automatically. The destination-credential test below
    iterates `DESTINATIONS`, a hand-written dict -- so a new output was checked
    for leaking someone else's secret and never for echoing its own. That is
    how `prometheus` went unchecked: it takes a PushGateway URL that may carry
    basic auth, and `prometheus.py` masks it, and nothing verified that.
    """
    registry = set(output_registry.list_available())
    accounted = set(DESTINATIONS) | NO_DESTINATION_CREDENTIAL

    assert registry - accounted == set(), (
        "output(s) checked for neither: add a destination with a planted "
        f"secret to DESTINATIONS, or list them in NO_DESTINATION_CREDENTIAL: "
        f"{sorted(registry - accounted)}"
    )
    assert accounted - registry == set(), (
        f"listed but not registered: {sorted(accounted - registry)}"
    )
