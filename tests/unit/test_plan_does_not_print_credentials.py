"""The execution plan is printed to a terminal, so it must not print passwords.

`--plan` rendered each load step as `Load data source 'db' from
DB:postgres://u:PWDLEAK123@host/db` - the raw `connection_uri`, password and
all. A user runs `--plan` to understand what a config will do and pastes the
table into a bug report or a PR description.

The companion to finding 441: the same class of gap, one command over. `--plan`
was checked while investigating that one and read as clean, because the probe
config's database source never reached a rendered step. The check was too
shallow, not the code correct.

The host is deliberately kept - a wrong hostname is the most common thing a
plan is read to diagnose, and masking it would make the step useless.
"""

import pytest

from heldtospec.config import RootConfig
from heldtospec.dry_run import DryRunConfig, DryRunExecutor, DryRunLevel

PASSWORD = "PWDLEAK123"
URI = f"postgres://u:{PASSWORD}@dbhost.internal:5432/analytics"


@pytest.fixture
def plan(tmp_path):
    import polars as pl

    data = tmp_path / "d.parquet"
    pl.DataFrame({"a": [1, 2, 3]}).write_parquet(data)
    config = RootConfig.model_validate(
        {
            "sources": [
                {"name": "s", "files": [{"alias": "a", "path": str(data)}]},
                {
                    "name": "db",
                    "files": [
                        {"alias": "b", "connection_uri": URI, "query": "select 1"}
                    ],
                },
            ],
            "validate": [
                {"name": "t", "dataset": "s", "scope": "table", "checks": ["row_count"]}
            ],
        }
    )
    executor = DryRunExecutor(
        config, DryRunConfig(level=DryRunLevel.PLAN, check_source_paths=False)
    )
    return executor.create_plan()


def _rendered(plan) -> str:
    return "\n".join(
        f"{step.id} {step.type} {step.description} {step.depends_on}"
        for step in plan.steps
    ) + "\n".join(str(item) for item in [*plan.issues, *plan.sources])


def test_the_password_is_not_in_the_plan(plan):
    assert PASSWORD not in _rendered(plan)


def test_the_step_is_still_diagnosable(plan):
    """Over-redaction would be its own defect: the step exists to tell you
    which source is loaded from where."""
    rendered = _rendered(plan)
    assert "dbhost.internal:5432/analytics" in rendered
    assert "postgres://" in rendered
    assert "load_db" in rendered


#: A file source can carry credentials in its URL as well. Only database URIs
#: were redacted, so `--plan` printed this one verbatim.
FILE_PASSWORD = "FILELEAK456"
FILE_URL = f"https://alice:{FILE_PASSWORD}@files.internal:8443/exports/orders.csv"


def test_a_password_in_a_file_url_is_not_in_the_plan():
    config = RootConfig.model_validate(
        {
            "sources": [
                {"name": "remote", "files": [{"alias": "a", "path": FILE_URL}]},
            ],
            "validate": [
                {
                    "name": "t",
                    "dataset": "remote",
                    "scope": "table",
                    "checks": ["row_count"],
                }
            ],
        }
    )
    executor = DryRunExecutor(
        config, DryRunConfig(level=DryRunLevel.PLAN, check_source_paths=False)
    )
    rendered = _rendered(executor.create_plan())

    assert FILE_PASSWORD not in rendered
    assert "files.internal:8443/exports/orders.csv" in rendered
