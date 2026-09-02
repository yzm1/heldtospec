from unittest.mock import MagicMock

import polars as pl
import pytest
import yaml

from heldtospec.cli.infer import handle_infer_command


@pytest.fixture
def mock_args(tmp_path):
    args = MagicMock()
    # Create valid csv
    data_path = tmp_path / "data.csv"
    pl.DataFrame({"a": [1, 2], "b": ["x", "y"]}).write_csv(data_path)
    args.path = str(data_path)
    args.output = None
    args.strictness = "moderate"
    return args


def test_infer_command_stdout(mock_args, capsys):
    handle_infer_command(mock_args)
    captured = capsys.readouterr()
    assert "version: '0.2'" in captured.out
    assert "name: inferred_schema_check" in captured.out


def test_infer_command_file_output(mock_args, tmp_path):
    out_file = tmp_path / "config.yaml"
    mock_args.output = str(out_file)
    handle_infer_command(mock_args)

    assert out_file.exists()
    content = out_file.read_text()
    assert "version: '0.2'" in content

    # Parse yaml to verify validity
    data = yaml.safe_load(content)
    # V2 config: sources is a list, and path is in files list
    assert data["sources"][0]["files"][0]["path"] == str(mock_args.path)


def test_infer_command_strictness_relaxed(mock_args, capsys):
    mock_args.strictness = "relaxed"
    handle_infer_command(mock_args)
    captured = capsys.readouterr()
    assert "# Strictness: relaxed" in captured.out


# --- Added by the cli/infer.py audit --------------------------------------
#
# `heldtospec infer` produced a config heldtospec itself refused to load. Checks were
# emitted as `{metric_name: params}`, but the schema requires
# `{name: ..., parameters: {...}}` - the form every example config uses:
#
#   validate.0.checks.0.ParameterizedMetric.name: Field required
#   validate.0.checks.0.ParameterizedMetric.schema_match: unknown option
#
# Per-column tasks also set `columns: [a, b]`, but AnalysisTask.columns is a
# dict mapping, so that failed too; the form is `column_metrics`.
#
# The loader was a second hardcoded format list with a "try parquet, then try
# CSV" fallback, and the handler returned None while main.py exited 0.

import argparse

import pytest

from heldtospec.errors import ExitCode


def _args(path, tmp_path, **kwargs):
    return argparse.Namespace(
        path=str(path),
        output=str(kwargs.pop("output", tmp_path / "out.yaml")),
        strictness=kwargs.pop("strictness", "moderate"),
    )


@pytest.fixture
def dataset(tmp_path):
    pl.DataFrame(
        {"id": [1, 2, 3, 4], "amount": [10.5, 20.0, 30.25, 40.0], "name": list("abcd")}
    ).write_csv(tmp_path / "d.csv")
    return tmp_path / "d.csv"


class TestGeneratedConfigLoads:
    @pytest.mark.parametrize("strictness", ["strict", "moderate", "relaxed"])
    def test_the_inferred_config_is_loadable(self, dataset, tmp_path, strictness):
        """The whole point of `infer`: heldtospec must accept what it produced."""
        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.cli.infer import handle_infer_command

        out = tmp_path / f"i_{strictness}.yaml"
        assert (
            handle_infer_command(
                _args(dataset, tmp_path, output=out, strictness=strictness)
            )
            == ExitCode.SUCCESS
        )
        cfg = load_configs_from_paths([out])  # must not raise
        assert cfg.analysis_tasks, "inferred config defines no tasks"

    def test_checks_use_the_documented_form(self, dataset, tmp_path):
        import yaml

        from heldtospec.cli.infer import handle_infer_command

        out = tmp_path / "i.yaml"
        handle_infer_command(_args(dataset, tmp_path, output=out))
        doc = yaml.safe_load(out.read_text(encoding="utf-8"))

        for task in doc["validate"]:
            for check in task.get("checks", []):
                if isinstance(check, dict):
                    assert "name" in check, f"shorthand check emitted: {check}"
            for rule in task.get("column_metrics", []):
                for check in rule.get("metrics", []):
                    if isinstance(check, dict):
                        assert "name" in check, f"shorthand check emitted: {check}"

    def test_per_column_tasks_use_column_metrics(self, dataset, tmp_path):
        import yaml

        from heldtospec.cli.infer import handle_infer_command

        out = tmp_path / "i.yaml"
        handle_infer_command(_args(dataset, tmp_path, output=out))
        doc = yaml.safe_load(out.read_text(encoding="utf-8"))
        for task in doc["validate"]:
            assert not isinstance(task.get("columns"), list), (
                "task sets `columns` as a list; AnalysisTask.columns is a dict"
            )

    def test_inferred_schema_preserves_the_exact_polars_dtype(self, tmp_path):
        """Generic ``integer`` made a UInt8 source fail its own schema check."""
        src = tmp_path / "unsigned.parquet"
        pl.DataFrame({"small_id": pl.Series([1, 2, 3], dtype=pl.UInt8)}).write_parquet(
            src
        )
        out = tmp_path / "unsigned.yaml"

        assert (
            handle_infer_command(_args(src, tmp_path, output=out)) == ExitCode.SUCCESS
        )
        doc = yaml.safe_load(out.read_text(encoding="utf-8"))
        schema_check = doc["validate"][0]["checks"][0]
        assert schema_check["parameters"]["expected_schema"] == {"small_id": "UInt8"}

        from heldtospec import validate

        result = validate(out)
        assert result.passed, result.to_dict()


class TestLoading:
    def test_jsonl_is_supported(self, tmp_path):
        from heldtospec.cli.infer import handle_infer_command

        src = tmp_path / "d.jsonl"
        pl.DataFrame({"id": [1, 2]}).write_ndjson(src)
        out = tmp_path / "j.yaml"
        assert (
            handle_infer_command(_args(src, tmp_path, output=out)) == ExitCode.SUCCESS
        )
        assert out.exists()

    def test_an_unsupported_file_is_reported(self, tmp_path, capsys):
        from heldtospec.cli.infer import handle_infer_command

        src = tmp_path / "notes.txt"
        src.write_text("just prose\n", encoding="utf-8")
        assert handle_infer_command(_args(src, tmp_path)) != ExitCode.SUCCESS
        assert "Unsupported file type" in capsys.readouterr().out

    def test_a_failed_write_is_reported(self, dataset, tmp_path, capsys):
        from heldtospec.cli.infer import handle_infer_command

        result = handle_infer_command(
            _args(dataset, tmp_path, output="/nonexistent-dir/x.yaml")
        )
        assert result != ExitCode.SUCCESS
        assert "Could not write config" in capsys.readouterr().out
