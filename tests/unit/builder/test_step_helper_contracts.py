"""Contracts for the non-I/O pieces of the interactive builder steps."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError as PydanticValidationError

from heldtospec.builder.steps import analysistask, datasource
from heldtospec.config import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    ParameterizedMetric,
    RootConfig,
)
from heldtospec.errors import ConfigError


class PromptQueue:
    """Small questionary stand-in with a separate queue per prompt type."""

    def __init__(self, **answers):
        self.answers = {kind: list(values) for kind, values in answers.items()}
        self.printed: list[str] = []

    def _prompt(self, kind):
        outer = self

        class Prompt:
            def ask(self):
                queue = outer.answers.get(kind, [])
                if not queue:
                    raise AssertionError(f"no scripted {kind} answer remains")
                return queue.pop(0)

        return Prompt()

    def path(self, *_args, **_kwargs):
        return self._prompt("path")

    def text(self, *_args, **_kwargs):
        return self._prompt("text")

    def select(self, *_args, **_kwargs):
        return self._prompt("select")

    def confirm(self, *_args, **_kwargs):
        return self._prompt("confirm")

    def checkbox(self, *_args, **_kwargs):
        return self._prompt("checkbox")

    def print(self, message, **_kwargs):
        self.printed.append(str(message))


def config_with_source(*, task_name: str | None = None) -> RootConfig:
    tasks = []
    if task_name is not None:
        tasks.append(
            AnalysisTask(
                name=task_name,
                data_source_name="source",
                scope="table",
                default_metrics=["row_count"],
            )
        )
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="source", files=[FileSource(alias="main", path="data.csv")]
            )
        ],
        analysis_tasks=tasks,
    )


def validation_error() -> PydanticValidationError:
    with pytest.raises(PydanticValidationError) as raised:
        FileSource.model_validate({})
    return raised.value


def test_task_name_prompt_retries_duplicates_and_preserves_cancellation(monkeypatch):
    prompts = PromptQueue(text=["existing", "unique"])
    monkeypatch.setattr(analysistask, "questionary", prompts)
    assert (
        analysistask._prompt_name(config_with_source(task_name="existing")) == "unique"
    )
    assert "already exists" in prompts.printed[0]

    monkeypatch.setattr(analysistask, "questionary", PromptQueue(text=[None]))
    assert analysistask._prompt_name(config_with_source()) is None


@pytest.mark.parametrize("columns", [["id", "value"], []])
def test_available_columns_reports_whether_inspection_succeeded(monkeypatch, columns):
    prompts = PromptQueue()
    monkeypatch.setattr(analysistask, "questionary", prompts)
    monkeypatch.setattr(
        analysistask, "_get_available_columns_for_estimator", lambda *_: columns
    )
    assert analysistask._available_columns(config_with_source(), "source") == columns
    assert ("Heuristic" if columns else "Could not determine") in prompts.printed[0]


def test_column_selection_supports_inferred_manual_and_cancelled_values(monkeypatch):
    monkeypatch.setattr(
        analysistask, "questionary", PromptQueue(select=["id"], text=[])
    )
    assert analysistask._select_or_enter_column("column", ["id"], "manual") == "id"

    manual = "(Not Applicable / Select Manually)"
    monkeypatch.setattr(
        analysistask,
        "questionary",
        PromptQueue(select=[manual], text=["custom_id"]),
    )
    assert (
        analysistask._select_or_enter_column("column", ["id"], "manual") == "custom_id"
    )

    monkeypatch.setattr(
        analysistask, "questionary", PromptQueue(select=[None], text=[])
    )
    assert analysistask._select_or_enter_column("column", ["id"], "manual") is None


def test_view_options_capture_grouped_aggregate_and_correlation_settings(monkeypatch):
    manual = "(Not Applicable / Select Manually)"
    prompts = PromptQueue(
        select=["grouped (Grouped Iterative Scope)", manual, "ordered_at"],
        text=["entity_id"],
    )
    monkeypatch.setattr(analysistask, "questionary", prompts)
    assert analysistask._prompt_view_options(["entity_id", "ordered_at"]) == (
        "grouped",
        {"id_col": "entity_id", "order_col": "ordered_at"},
    )

    prompts = PromptQueue(
        select=["aggregate (Slice Aggregate Scope)"], text=["first,last"]
    )
    monkeypatch.setattr(analysistask, "questionary", prompts)
    assert analysistask._prompt_view_options(["first", "last"]) == (
        "aggregate",
        {"column_range": "first,last"},
    )

    prompts = PromptQueue(
        select=["predictor_target_correlation (Impact Scope)"],
        checkbox=[["segment"], ["feature"], ["target"]],
    )
    monkeypatch.setattr(analysistask, "questionary", prompts)
    assert analysistask._prompt_view_options(["segment", "feature", "target"]) == (
        "predictor_target_correlation",
        {
            "group_by_cols": ["segment"],
            "predictor_cols": ["feature"],
            "target_cols": ["target"],
        },
    )


def test_view_options_abort_incomplete_scopes_and_normalize_unknown_choices(
    monkeypatch,
):
    monkeypatch.setattr(analysistask, "questionary", PromptQueue(select=[None]))
    assert analysistask._prompt_view_options([]) is None

    monkeypatch.setattr(
        analysistask, "questionary", PromptQueue(select=["third-party scope"])
    )
    assert analysistask._prompt_view_options([]) == ("columns", {})

    monkeypatch.setattr(
        analysistask,
        "questionary",
        PromptQueue(select=["grouped (Grouped Iterative Scope)", None]),
    )
    assert analysistask._prompt_view_options(["id"]) is None

    monkeypatch.setattr(
        analysistask,
        "questionary",
        PromptQueue(
            select=["aggregate (Slice Aggregate Scope)"],
            text=[None],
        ),
    )
    assert analysistask._prompt_view_options(["id"]) is None


def test_metric_parameterization_retains_only_nonempty_parameter_sets(monkeypatch):
    monkeypatch.setattr(
        analysistask,
        "prompt_metric_parameters",
        MagicMock(side_effect=[{"minimum": 1}, {}]),
    )
    metrics = analysistask._parameterize_metrics(["bounded", "simple"])
    assert metrics[0] == ParameterizedMetric(name="bounded", parameters={"minimum": 1})
    assert metrics[1] == "simple"


def test_column_rules_skip_empty_selections_and_build_parameterized_rules(monkeypatch):
    prompts = PromptQueue(
        confirm=[True],
        text=["ignored", "amount,total", "done"],
        checkbox=[[], ["row_count"]],
    )
    monkeypatch.setattr(analysistask, "questionary", prompts)
    monkeypatch.setattr(analysistask, "_parameterize_metrics", lambda names: names)
    rules = analysistask._prompt_column_rules(["row_count"])
    assert rules is not None
    assert len(rules) == 1
    assert rules[0].cols == ["amount", "total"]
    assert "No metrics selected" in prompts.printed[0]

    monkeypatch.setattr(analysistask, "questionary", PromptQueue(confirm=[None]))
    assert analysistask._prompt_column_rules(["row_count"]) is None


def test_invalid_column_rule_is_reported_and_skipped(monkeypatch):
    prompts = PromptQueue(
        confirm=[True], text=["amount", "done"], checkbox=[["metric"]]
    )
    monkeypatch.setattr(analysistask, "questionary", prompts)
    with patch.object(analysistask, "ColumnMetricRule", side_effect=validation_error()):
        assert analysistask._prompt_column_rules(["metric"]) == []
    assert "Error in column rule" in prompts.printed[0]


def test_metric_prompt_distinguishes_no_registry_cancel_and_success(monkeypatch):
    prompts = PromptQueue()
    monkeypatch.setattr(analysistask, "questionary", prompts)
    monkeypatch.setattr(analysistask, "get_all_metrics", lambda: {})
    assert analysistask._prompt_metrics() == ([], [])
    assert "No metrics registered" in prompts.printed[0]

    monkeypatch.setattr(analysistask, "questionary", PromptQueue(checkbox=[None]))
    monkeypatch.setattr(analysistask, "get_all_metrics", lambda: {"metric": object()})
    assert analysistask._prompt_metrics() is None

    monkeypatch.setattr(analysistask, "questionary", PromptQueue(checkbox=[["metric"]]))
    monkeypatch.setattr(analysistask, "_parameterize_metrics", lambda names: names)
    monkeypatch.setattr(analysistask, "_prompt_column_rules", lambda _names: [])
    assert analysistask._prompt_metrics() == (["metric"], [])


def test_estimator_prompt_rejects_missing_sources_and_invalid_final_models(monkeypatch):
    prompts = PromptQueue()
    monkeypatch.setattr(analysistask, "questionary", prompts)
    assert analysistask.prompt_estimator(RootConfig()) is None
    assert "No datasets defined" in prompts.printed[0]

    prompts = PromptQueue(select=["source"])
    monkeypatch.setattr(analysistask, "questionary", prompts)
    monkeypatch.setattr(analysistask, "_prompt_name", lambda _config: "task")
    monkeypatch.setattr(analysistask, "_available_columns", lambda *_: [])
    monkeypatch.setattr(
        analysistask, "_prompt_view_options", lambda _columns: ("table", {})
    )
    monkeypatch.setattr(analysistask, "_prompt_metrics", lambda: (["row_count"], []))
    monkeypatch.setattr(analysistask, "prompt_thresholds", lambda _metrics: {})
    with patch.object(
        analysistask, "AnalysisTask", side_effect=ConfigError("bad task")
    ):
        assert analysistask.prompt_estimator(config_with_source()) is None
    assert "Error creating estimator" in prompts.printed[0]


def test_path_and_alias_prompt_retries_missing_files_and_duplicate_aliases(
    monkeypatch, tmp_path
):
    existing = tmp_path / "sales-data.csv"
    existing.touch()
    prompts = PromptQueue(
        path=[str(tmp_path / "missing.csv"), str(existing), str(existing)],
        text=["taken", "sales"],
    )
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource._prompt_path_and_alias(["taken"]) == (existing, "sales")
    assert any("File not found" in message for message in prompts.printed)
    assert any("already used" in message for message in prompts.printed)

    monkeypatch.setattr(datasource, "questionary", PromptQueue(path=[None]))
    assert datasource._prompt_path_and_alias([]) is None

    monkeypatch.setattr(
        datasource,
        "questionary",
        PromptQueue(path=[str(existing)], text=[None]),
    )
    assert datasource._prompt_path_and_alias([]) is None


@pytest.mark.parametrize(
    ("prompts", "available", "expected"),
    [
        (PromptQueue(select=[None]), ["a"], (False, "All")),
        (
            PromptQueue(select=["None (existence check only)"]),
            ["a"],
            (True, "None"),
        ),
        (PromptQueue(select=["All"]), ["a"], (True, "All")),
        (
            PromptQueue(select=["Specify list"], checkbox=[["a"]]),
            ["a", "b"],
            (True, ["a"]),
        ),
        (
            PromptQueue(select=["Specify list"], checkbox=[[]]),
            ["a"],
            (True, "None"),
        ),
        (
            PromptQueue(select=["Specify list"], text=["a, b"]),
            [],
            (True, ["a", "b"]),
        ),
        (
            PromptQueue(select=["Specify list"], text=[None]),
            [],
            (False, "All"),
        ),
    ],
)
def test_column_policy_prompt_has_explicit_cancel_and_empty_semantics(
    monkeypatch, prompts, available, expected
):
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource._prompt_columns(available) == expected


def test_rename_prompt_records_changes_and_preserves_cancellation(monkeypatch):
    prompts = PromptQueue(confirm=[True], select=["a", "Done"], text=["renamed"])
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource._prompt_renames(["a", "b"], []) == (
        True,
        {"a": "renamed"},
    )

    monkeypatch.setattr(datasource, "questionary", PromptQueue(confirm=[None]))
    assert datasource._prompt_renames("All", ["a"]) == (False, {})


@pytest.mark.parametrize(
    ("prompts", "expected"),
    [
        (PromptQueue(confirm=[None]), (False, None)),
        (PromptQueue(confirm=[False]), (True, None)),
        (PromptQueue(confirm=[True], text=[None]), (False, None)),
        (PromptQueue(confirm=[True], text=["amount > 0"]), (True, "amount > 0")),
    ],
)
def test_row_filter_prompt_preserves_cancel_and_empty_semantics(
    monkeypatch, prompts, expected
):
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource._prompt_row_query() == expected


@pytest.mark.parametrize(
    ("path", "available", "prompts", "expected"),
    [
        (Path("data.json"), [], PromptQueue(confirm=[None]), (False, None, None)),
        (Path("data.json"), [], PromptQueue(confirm=[False]), (True, None, None)),
        (
            Path("data.json"),
            [],
            PromptQueue(confirm=[True], text=["results.rows"]),
            (True, "results.rows", None),
        ),
        (Path("data.csv"), ["a"], PromptQueue(confirm=[None]), (False, None, None)),
        (Path("data.csv"), ["a"], PromptQueue(confirm=[False]), (True, None, None)),
        (
            Path("data.csv"),
            ["payload"],
            PromptQueue(confirm=[True], checkbox=[["payload"]]),
            (True, None, ["payload"]),
        ),
        (
            Path("data.csv"),
            [],
            PromptQueue(
                confirm=[True],
                checkbox=[["(Enter manually)"]],
                text=["left, right"],
            ),
            (True, None, ["left", "right"]),
        ),
    ],
)
def test_json_options_handle_nested_and_json_string_columns(
    monkeypatch, path, available, prompts, expected
):
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource._prompt_json_options(path, available) == expected


@pytest.mark.parametrize(
    ("target", "return_value"),
    [
        ("_prompt_path_and_alias", None),
        ("_prompt_columns", (False, "All")),
        ("_prompt_renames", (False, {})),
        ("_prompt_row_query", (False, None)),
        ("_prompt_json_options", (False, None, None)),
    ],
)
def test_file_prompt_aborts_when_any_stage_is_cancelled(
    monkeypatch, tmp_path, target, return_value
):
    data_file = tmp_path / "data.csv"
    data_file.touch()
    monkeypatch.setattr(datasource, "questionary", PromptQueue())
    monkeypatch.setattr(datasource, "inspect_file_schema", lambda _path: ["a"])
    monkeypatch.setattr(
        datasource,
        "_prompt_path_and_alias",
        lambda _aliases: (data_file, "main"),
    )
    monkeypatch.setattr(datasource, "_prompt_columns", lambda _columns: (True, "All"))
    monkeypatch.setattr(datasource, "_prompt_renames", lambda *_: (True, {}))
    monkeypatch.setattr(datasource, "_prompt_row_query", lambda: (True, None))
    monkeypatch.setattr(
        datasource, "_prompt_json_options", lambda *_: (True, None, None)
    )
    monkeypatch.setattr(datasource, target, MagicMock(return_value=return_value))
    assert datasource.prompt_file_spec([]) is None


def test_file_prompt_requires_confirmation_when_schema_inspection_fails(
    monkeypatch, tmp_path
):
    data_file = tmp_path / "unknown.data"
    data_file.touch()
    monkeypatch.setattr(
        datasource,
        "_prompt_path_and_alias",
        lambda _aliases: (data_file, "main"),
    )
    monkeypatch.setattr(datasource, "inspect_file_schema", lambda _path: [])
    monkeypatch.setattr(datasource, "questionary", PromptQueue(confirm=[False]))
    assert datasource.prompt_file_spec([]) is None


def test_invalid_file_model_is_reported_instead_of_escaping(monkeypatch, tmp_path):
    data_file = tmp_path / "data.csv"
    data_file.touch()
    prompts = PromptQueue()
    monkeypatch.setattr(datasource, "questionary", prompts)
    monkeypatch.setattr(
        datasource,
        "_prompt_path_and_alias",
        lambda _aliases: (data_file, "main"),
    )
    monkeypatch.setattr(datasource, "inspect_file_schema", lambda _path: ["a"])
    monkeypatch.setattr(datasource, "_prompt_columns", lambda _columns: (True, "All"))
    monkeypatch.setattr(datasource, "_prompt_renames", lambda *_: (True, {}))
    monkeypatch.setattr(datasource, "_prompt_row_query", lambda: (True, None))
    monkeypatch.setattr(
        datasource, "_prompt_json_options", lambda *_: (True, None, None)
    )
    with patch.object(datasource, "FileSource", side_effect=validation_error()):
        assert datasource.prompt_file_spec([]) is None
    assert "Error creating file spec" in prompts.printed[0]


def test_dataset_prompt_retries_names_requires_files_and_builds_valid_joins(
    monkeypatch,
):
    first = FileSource(alias="left", path="left.csv")
    second = FileSource(alias="right", path="right.csv")
    prompts = PromptQueue(
        text=[
            "duplicate",
            "joined",
            "",
            "right.id",
            "left",
            "right",
            "left.id",
            "right.id",
        ],
        confirm=[True, True, False, True, True, True, False],
        select=["inner", "inner", "left"],
    )
    monkeypatch.setattr(datasource, "questionary", prompts)
    monkeypatch.setattr(
        datasource, "prompt_file_spec", MagicMock(side_effect=[first, second])
    )
    result = datasource.prompt_dataset(["duplicate"])
    assert result is not None
    assert result.name == "joined"
    assert len(result.files) == 2
    assert len(result.join) == 1
    assert result.join[0].how == "left"
    assert any("already exists" in message for message in prompts.printed)
    assert any("incomplete" in message for message in prompts.printed)
    assert any("Invalid key format" in message for message in prompts.printed)

    monkeypatch.setattr(datasource, "questionary", PromptQueue(text=[None]))
    assert datasource.prompt_dataset([]) is None

    prompts = PromptQueue(text=["empty"], confirm=[False])
    monkeypatch.setattr(datasource, "questionary", prompts)
    assert datasource.prompt_dataset([]) is None
    assert "must have at least one file" in prompts.printed[0]
