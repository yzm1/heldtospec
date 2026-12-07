"""Subcommands print their own errors, so each one redacts its own.

`print_error` redacts the main error panel (see
`test_an_error_panel_does_not_print_credentials.py`), but `contract`,
`contract init`, `create-plugin` and `doctor` print exception text with
`console.print` directly. A source URL carrying a password reached the
terminal through every one of them. Each test here forces one of those paths
with a message that quotes such a URL.
"""

from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock

import polars as pl
import pytest
from rich.console import Console

from heldtospec.cli import contract as contract_cli
from heldtospec.cli import contract_init, create_plugin, doctor
from heldtospec.errors import ExitCode

# Low entropy on purpose: a random-looking value trips the secret scan on
# every commit that touches this line.
PASSWORD = "SUBCMDLEAKLEAK"
URL = f"https://alice:{PASSWORD}@files.internal/exports/orders.csv"


def _flat(text: str) -> str:
    # Rich wraps long lines; a URL split across two must still be caught.
    return "".join(text.split())


@pytest.mark.parametrize("subcommand", ["verify", "prove"])
def test_a_malformed_reference_is_redacted(subcommand, monkeypatch, capsys):
    monkeypatch.setattr(contract_cli, "discover_and_load_all_metrics", MagicMock())
    monkeypatch.setattr(contract_cli, "console", Console(color_system=None))
    args = Namespace(
        contract_command=subcommand,
        contract_path="contract.yaml",
        data_path="data.csv",
        reference=[URL],  # no "=", so it is rejected and quoted back
    )

    assert contract_cli.handle_contract_command(args) == ExitCode.CONFIG_ERROR
    out = _flat(capsys.readouterr().out)
    assert "--referenceexpectsALIAS=PATH" in out
    assert PASSWORD not in out


def test_contract_init_redacts_a_load_failure(monkeypatch, capsys):
    def fail(_path):
        raise OSError(f"could not open {URL}")

    monkeypatch.setattr(contract_init, "_load_dataframe", fail)
    args = Namespace(path="orders.csv", name="orders", output=None)

    assert contract_init.handle_contract_init(args) == ExitCode.DATA_ERROR
    out = _flat(capsys.readouterr().out)
    assert "Errorloadingdata" in out
    assert PASSWORD not in out


def test_contract_init_redacts_a_write_failure(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(
        contract_init, "_load_dataframe", lambda _path: pl.DataFrame({"id": [1, 2]})
    )

    def fail(self, *args, **kwargs):
        raise OSError(f"read-only mount backing {URL}")

    monkeypatch.setattr(Path, "write_text", fail)
    args = Namespace(path="orders.csv", name="orders", output=tmp_path / "c.yaml")

    assert contract_init.handle_contract_init(args) == ExitCode.UNEXPECTED_ERROR
    out = _flat(capsys.readouterr().out)
    assert "Couldnotwritecontract" in out
    assert PASSWORD not in out


@pytest.mark.parametrize(
    "error",
    [OSError(f"no space left writing {URL}"), RuntimeError(f"unexpected {URL}")],
    ids=["os-error", "any-other-error"],
)
def test_create_plugin_redacts_its_error(error, monkeypatch, capsys, tmp_path):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(create_plugin.shutil, "copytree", fail)

    assert create_plugin.create_plugin("zzz", str(tmp_path)) == 1
    out = _flat(capsys.readouterr().out)
    assert "Errorcreatingplugin" in out
    assert PASSWORD not in out


def test_doctor_redacts_an_unexpected_config_error(monkeypatch, tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("sources: []\n", encoding="utf-8")

    def fail(_paths):
        raise RuntimeError(f"fetching include {URL} failed")

    monkeypatch.setattr(doctor, "load_configs_from_paths", fail)
    console = Console(record=True, color_system=None)

    assert doctor.check_config(console, str(config), quiet=True) is True
    out = _flat(console.export_text())
    assert "Unexpectederrorloadingconfig" in out
    assert PASSWORD not in out
