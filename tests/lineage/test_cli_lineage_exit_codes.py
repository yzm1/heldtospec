"""`heldtospec lineage` must report failures through its exit code.

All four handlers returned None while `main.py` called `sys.exit(0)`, so every
path reported success: a config that failed to load, a malformed `--column`,
and - most pointedly - `lineage validate` printing a list of problems and then
exiting 0. A validate subcommand that cannot fail is no use in the CI gate
that is its reason to exist.

`impact` also answered "No impact found" for a node that is not in the graph
at all, so a typo in `--dataset` read as "nothing depends on this".
"""

import argparse

import polars as pl
import pytest

from heldtospec.cli.lineage import handle_lineage_command
from heldtospec.errors import ExitCode


@pytest.fixture
def configs(tmp_path):
    pl.DataFrame({"id": [1, 2]}).write_csv(tmp_path / "d.csv")
    (tmp_path / "good.yaml").write_text(
        "sources:\n"
        "  - name: d\n"
        "    files: [{alias: main, path: d.csv}]\n"
        "validate:\n"
        "  - name: t\n"
        "    dataset: d\n"
        "    scope: table\n"
        "    checks: [row_count]\n",
        encoding="utf-8",
    )
    (tmp_path / "bad.yaml").write_text(
        "sources:\n  - name: d\n    bogus: 1\n", encoding="utf-8"
    )
    (tmp_path / "unused.yaml").write_text(
        "sources:\n"
        "  - name: d\n"
        "    files: [{alias: main, path: d.csv}]\n"
        "  - name: never_used\n"
        "    files: [{alias: main, path: d.csv}]\n"
        "validate:\n"
        "  - name: t\n"
        "    dataset: d\n"
        "    scope: table\n"
        "    checks: [row_count]\n",
        encoding="utf-8",
    )
    return tmp_path


def _args(configs, command, name="good.yaml", **kwargs):
    return argparse.Namespace(
        lineage_command=command,
        config=[str(configs / name)],
        format=kwargs.pop("format", "mermaid"),
        orientation=kwargs.pop("orientation", "LR"),
        column=kwargs.pop("column", None),
        dataset=kwargs.pop("dataset", None),
        file=kwargs.pop("file", None),
        check=kwargs.pop("check", None),
    )


class TestValidateIsGateable:
    def test_a_clean_graph_succeeds(self, configs, monkeypatch):
        monkeypatch.chdir(configs)
        assert handle_lineage_command(_args(configs, "validate")) == ExitCode.SUCCESS

    def test_issues_are_reported_through_the_exit_code(self, configs, monkeypatch):
        """This printed "Found 1 issues" and then exited 0."""
        monkeypatch.chdir(configs)
        result = handle_lineage_command(_args(configs, "validate", "unused.yaml"))
        assert result != ExitCode.SUCCESS

    def test_a_bad_config_is_reported(self, configs, monkeypatch):
        monkeypatch.chdir(configs)
        assert handle_lineage_command(_args(configs, "validate", "bad.yaml")) != 0


class TestOtherSubcommands:
    @pytest.mark.parametrize("command", ["show", "impact", "deps", "validate"])
    def test_a_bad_config_never_reports_success(self, configs, monkeypatch, command):
        monkeypatch.chdir(configs)
        args = _args(configs, command, "bad.yaml", dataset="d", check="t")
        assert handle_lineage_command(args) != ExitCode.SUCCESS

    def test_show_succeeds_on_a_good_config(self, configs, monkeypatch, capsys):
        monkeypatch.chdir(configs)
        assert handle_lineage_command(_args(configs, "show")) == ExitCode.SUCCESS
        assert capsys.readouterr().out.strip(), "show printed nothing"

    def test_malformed_column_is_rejected(self, configs, monkeypatch):
        monkeypatch.chdir(configs)
        args = _args(configs, "impact", column="no_dot_here")
        assert handle_lineage_command(args) != ExitCode.SUCCESS


class TestUnknownNodesAreNotNoImpact:
    def test_an_unknown_dataset_is_an_error(self, configs, monkeypatch, capsys):
        """A typo used to read as "nothing depends on this", exit 0."""
        monkeypatch.chdir(configs)
        args = _args(configs, "impact", dataset="nosuchds")
        assert handle_lineage_command(args) != ExitCode.SUCCESS
        assert "not in this config" in capsys.readouterr().out

    def test_a_real_dataset_still_succeeds(self, configs, monkeypatch):
        """The risk of the check is failing legitimate 'no impact' answers."""
        monkeypatch.chdir(configs)
        args = _args(configs, "impact", dataset="d")
        assert handle_lineage_command(args) == ExitCode.SUCCESS

    def test_an_unknown_check_is_an_error(self, configs, monkeypatch, capsys):
        monkeypatch.chdir(configs)
        args = _args(configs, "deps", check="nosuchcheck")
        assert handle_lineage_command(args) != ExitCode.SUCCESS
        assert "no check named" in capsys.readouterr().out

    def test_a_real_check_succeeds(self, configs, monkeypatch):
        monkeypatch.chdir(configs)
        args = _args(configs, "deps", check="t")
        assert handle_lineage_command(args) == ExitCode.SUCCESS


class TestValidateCatchesWhatTheRunWouldReject:
    """Through the real handler, not just the analyzer.

    The metric check only works because the handler loads metrics the same way
    a run does - `discover_and_load_all_metrics(current_config=config)`, which
    is what picks up a config's own `metric_packages`. Get that wrong and the
    command turns into a false-failure generator for anyone with a custom
    metric, which is worse than the miss it replaces.
    """

    def _write(self, configs, name, body):
        (configs / name).write_text(body, encoding="utf-8")
        return name

    def test_an_undefined_dataset_fails_the_gate(self, configs, monkeypatch, capsys):
        monkeypatch.chdir(configs)
        name = self._write(
            configs,
            "dangling.yaml",
            "sources:\n"
            "  - name: d\n"
            "    files: [{alias: main, path: d.csv}]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: table\n"
            "    checks: [row_count]\n"
            "  - name: t2\n"
            "    dataset: NO_SUCH_DATASET\n"
            "    scope: table\n"
            "    checks: [row_count]\n",
        )
        assert (
            handle_lineage_command(_args(configs, "validate", name)) != ExitCode.SUCCESS
        )
        out = capsys.readouterr().out
        assert "NO_SUCH_DATASET" in out
        assert "t2" in out

    def test_an_unregistered_metric_fails_the_gate(self, configs, monkeypatch, capsys):
        monkeypatch.chdir(configs)
        name = self._write(
            configs,
            "badmetric.yaml",
            "sources:\n"
            "  - name: d\n"
            "    files: [{alias: main, path: d.csv}]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: table\n"
            "    checks: [no_such_metric_at_all]\n",
        )
        assert (
            handle_lineage_command(_args(configs, "validate", name)) != ExitCode.SUCCESS
        )
        assert "no_such_metric_at_all" in capsys.readouterr().out

    def test_a_config_supplied_metric_package_is_not_reported_unknown(
        self, configs, monkeypatch
    ):
        """The false-positive that would make this check unusable."""
        monkeypatch.chdir(configs)
        monkeypatch.syspath_prepend(str(configs))
        (configs / "heldtospec_custom_metrics_probe").mkdir()
        (configs / "heldtospec_custom_metrics_probe" / "__init__.py").write_text(
            "from heldtospec.registry import register\n"
            "\n"
            "\n"
            '@register(description="probe")\n'
            "def probe_custom_metric_for_lineage(df) -> float:\n"
            "    return 1.0\n",
            encoding="utf-8",
        )
        name = self._write(
            configs,
            "custom.yaml",
            "metric_packages: [heldtospec_custom_metrics_probe]\n"
            "sources:\n"
            "  - name: d\n"
            "    files: [{alias: main, path: d.csv}]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: table\n"
            "    checks: [probe_custom_metric_for_lineage]\n",
        )
        assert (
            handle_lineage_command(_args(configs, "validate", name)) == ExitCode.SUCCESS
        )
