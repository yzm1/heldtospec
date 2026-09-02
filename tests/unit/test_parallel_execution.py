from concurrent.futures import Executor
from unittest.mock import MagicMock, patch

from heldtospec.config import RootConfig
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import DegradationMode

# Mock the model classes if they are hard to instantiate or just use MagicMock with specs
# Assuming RootConfig, DataSourceDef, AnalysisTask are available
# In unit tests, we often mock them completely


@patch("heldtospec.pipeline_executor.build_dataset")
@patch("heldtospec.pipeline_executor.run_analysis_task")
def test_pipeline_passes_executor(mock_run_task, mock_build_ds):
    """Test that PipelineExecutor.execute passes the executor down to helpers."""

    # Setup Config with Mocks
    cfg = MagicMock(spec=RootConfig)

    ds_def = MagicMock()
    ds_def.name = "source1"
    cfg.data_sources = [ds_def]

    task1 = MagicMock()
    task1.name = "task1"
    task1.data_source_name = "source1"
    task1.scope = "each_column"
    task1.scope_options = None
    cfg.analysis_tasks = [task1]

    cfg.degradation = MagicMock()

    # Setup Helpers Mocks
    mock_build_ds.return_value = MagicMock()
    mock_run_task.return_value = ([], 0, [])

    # Mock Executor
    mock_executor = MagicMock(spec=Executor)

    # Execution
    executor = PipelineExecutor(mode=DegradationMode.ALLOW_PARTIAL)
    executor.execute(cfg, executor=mock_executor)

    # Assertion
    # Check build_dataset received the executor
    mock_build_ds.assert_called_once_with(
        ds_def,
        executor=mock_executor,
        retry_policy=None,
        sampling_config=None,
        degradation_policy=cfg.degradation.model_copy.return_value,
    )

    # Check run_analysis_task received the executor
    # We need to check kwargs specifically because arguments might be positional or kwarg
    args, kwargs = mock_run_task.call_args
    assert kwargs.get("executor") == mock_executor
