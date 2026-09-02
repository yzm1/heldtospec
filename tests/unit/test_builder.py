import ast
import inspect
from unittest.mock import MagicMock, patch

from heldtospec.builder.steps.datasource import prompt_dataset, prompt_file_spec
from heldtospec.config import DataSourceDefinition, FileSource


@patch("heldtospec.builder.steps.datasource.questionary")
def test_prompt_file_spec_success(mock_questionary, tmp_path):
    # Setup mock file
    data_file = tmp_path / "data.csv"
    data_file.touch()

    # Mock questionary chain
    # path -> ask() -> str
    mock_questionary.path.return_value.ask.return_value = str(data_file)
    # text (alias) -> ask() -> str
    mock_questionary.text.return_value.ask.return_value = "my_alias"
    # select (cols) -> ask() -> str
    mock_questionary.select.return_value.ask.return_value = "All"
    # confirm (rename) -> ask() -> bool
    mock_questionary.confirm.side_effect = [
        MagicMock(ask=MagicMock(return_value=False)),  # rename?
        MagicMock(ask=MagicMock(return_value=False)),  # filter?
        MagicMock(ask=MagicMock(return_value=False)),  # json cols?
    ]

    # Mock inspect_file_schema to return some columns
    with patch(
        "heldtospec.builder.steps.datasource.inspect_file_schema",
        return_value=["col1", "col2"],
    ):
        result = prompt_file_spec([])

    assert isinstance(result, FileSource)
    assert result.alias == "my_alias"
    assert result.path == str(data_file)
    assert result.cols == "All"


@patch("heldtospec.builder.steps.datasource.questionary")
def test_prompt_dataset_success(mock_questionary, tmp_path):
    # Mock dataset name
    mock_questionary.text.return_value.ask.return_value = "my_dataset"

    # Mock adding files loop
    # confirm (add file?) -> True, then False
    confirm_mock = MagicMock()
    confirm_mock.ask.side_effect = [True, False]
    mock_questionary.confirm.return_value = confirm_mock

    # Mock prompt_file_spec to return a dummy file spec
    dummy_file = FileSource(alias="f1", path="dummy.csv")

    with patch(
        "heldtospec.builder.steps.datasource.prompt_file_spec", return_value=dummy_file
    ):
        result = prompt_dataset([])

    assert isinstance(result, DataSourceDefinition)
    assert result.name == "my_dataset"
    assert len(result.files) == 1
    assert result.files[0].alias == "f1"


def test_retry_prompts_use_loops_instead_of_recursive_calls():
    for function in (prompt_file_spec, prompt_dataset):
        tree = ast.parse(inspect.getsource(function))
        recursive_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == function.__name__
        ]
        assert recursive_calls == []
