# tests/conftest.py
import logging
import os
import sys

# Ensure src is in sys.path for all tests
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest
from hypothesis import settings
from hypothesis import strategies as st

# No per-example deadline. Under xdist the first example of a test pays for
# imports and warm-up: 355 ms against the 200 ms default, then under 1 ms. That
# failed tests at random for speed, which none of them claims. Five property
# files had already turned it off one by one.
settings.register_profile("heldtospec", deadline=None)
settings.load_profile("heldtospec")


#: What a Windows process needs to start at all. Without SYSTEMROOT and its
#: neighbours, Polars cannot even detect the CPU ("unknown feature flag:
#: 'sse3'") and every CLI subprocess failed before reaching our code.
_WINDOWS_SYSTEM_VARS = (
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "PATHEXT",
    "COMSPEC",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
)


def isolated_env(posix_path: str = "/usr/bin:/bin", **extra: str) -> dict[str, str]:
    """A minimal environment for running the CLI in a subprocess.

    Nothing of the caller's environment leaks in, so a HELDTOSPEC_* variable
    on the machine running the suite cannot change a result. On Windows the
    system variables above are kept, because a process cannot start without
    them.
    """
    if sys.platform == "win32":
        env = {k: os.environ[k] for k in _WINDOWS_SYSTEM_VARS if k in os.environ}
    else:
        env = {"PATH": posix_path}
    env.update(extra)
    return env


@pytest.fixture(autouse=True)
def _console_redaction_starts_on():
    """Give every test the default `--redact-secrets`.

    `main()` applies the flag to a module-level switch, and a test that calls
    it with `redact_secrets=False` used to leave redaction off for whatever
    ran next in the same worker. Eight redaction tests then failed, but only
    in CI, where fewer workers put more files in each process.
    """
    from heldtospec.cli.errors import set_display_redaction

    set_display_redaction(True)
    yield
    set_display_redaction(True)


# --- Directory Fixtures (Unchanged) ---


@pytest.fixture(scope="session")
def test_data_dir_session(tmp_path_factory):
    """Session-scoped temporary directory for generating test data."""
    return tmp_path_factory.mktemp(
        "heldtospec_test_data_session"
    )  # Added _session for clarity


@pytest.fixture
def test_data_dir(tmp_path):
    """Function-scoped temporary directory (using pytest's built-in tmp_path)."""
    data_path = tmp_path / "data"
    data_path.mkdir(exist_ok=True)
    return data_path


# --- Sample Data Files (Unchanged, but ensure paths are relative if tests change CWD) ---


@pytest.fixture(scope="session")
def sample_csv_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_basic.csv"
    if not path.exists():  # Create only if it doesn't exist (session scope)
        df = pl.DataFrame(
            {
                "id": [1, 2, 3, 4],
                "group": ["A", "A", "B", "B"],
                "value1": [10, 12, 100, 105],
                "value2": [0.1, 0.2, None, 0.4],
                "text": ["apple", "banana", "apple", "orange"],
            }
        )
        df.write_csv(path)
    return path


@pytest.fixture(scope="session")
def sample_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_basic.json"
    if not path.exists():
        data = [
            {"id": 1, "name": "itemA", "category": "X"},
            {"id": 2, "name": "itemB", "category": "Y"},
            {"id": 3, "name": "itemC", "category": "X"},
        ]
        with open(path, "w") as f:
            json.dump(data, f)
    return path


@pytest.fixture(scope="session")
def sample_nested_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_nested.json"
    if not path.exists():
        data = {
            "metadata": {"source": "test", "timestamp": "2025-01-01"},
            "results": [
                {
                    "item_id": "i1",
                    "score": 95.5,
                    "details": {"valid": True, "count": 5},
                },
                {
                    "item_id": "i2",
                    "score": 88.0,
                    "details": {"valid": False, "count": 2},
                },
                {
                    "item_id": "i3",
                    "score": 99.1,
                    "details": {"valid": True, "count": 10},
                },
            ],
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    return path


@pytest.fixture(scope="session")
def sample_csv_with_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_with_json_col.csv"
    if not path.exists():
        df = pl.DataFrame(
            {
                "record_id": ["R1", "R2", "R3"],
                "attributes": [
                    '{"color": "red", "size": 10}',
                    '{"color": "blue", "size": 5, "extra": true}',
                    '{"color": "red", "size": 12}',
                ],
                "other_data": [100, 200, 150],
            }
        )
        df.write_csv(path)
    return path


# --- Sample Config Files (Updated basic_config_yaml) ---


@pytest.fixture
def basic_config_yaml_content(
    sample_csv_path: Path,
) -> str:  # Renamed to avoid confusion
    """Provides YAML content string for a basic config, updated for new model names."""
    # Ensure path is correctly formatted for YAML, especially on Windows
    escaped_path = str(sample_csv_path).replace("\\", "\\\\")
    return f"""
data_sources: # Renamed from datasets
  - name: ds_basic
    files:
      - alias: f_csv
        path: "{escaped_path}"
analysis_tasks: # Renamed from estimators
  - name: task_basic # Renamed from est_basic
    dataset: ds_basic # Now data_source_name, but alias "dataset" works
    view: column_global # Renamed from vertical-multi, now data_view_strategy (alias "view")
    # strategy_options: {{}} # Explicitly empty if no options for column_global
    default_metrics: [data_exists_in_slice] # Assuming this metric exists
"""


@pytest.fixture
def config_file_factory(tmp_path):
    """Factory to create temporary config files."""

    def _create_config(filename: str, content: str):
        path = tmp_path / filename
        path.write_text(content)
        return path

    return _create_config


@pytest.fixture
def basic_config_file(config_file_factory, basic_config_yaml_content):
    """Creates a basic config file using the factory and new YAML content."""
    return config_file_factory("basic_config.yaml", basic_config_yaml_content)


# --- Task 6.1.8: DataFrame Fixtures ---


@pytest.fixture
def sample_csv_df() -> pl.DataFrame:
    """Provides a sample CSV-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "group": ["A", "A", "B", "B", "C"],
            "value1": [10, 12, 100, 105, 50],
            "value2": [0.1, 0.2, None, 0.4, 0.3],
            "text": ["apple", "banana", "apple", "orange", "grape"],
            "score": [85.5, 92.0, 78.5, 88.0, 95.5],
        }
    )


@pytest.fixture
def sample_json_df() -> pl.DataFrame:
    """Provides a sample JSON-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4],
            "name": ["itemA", "itemB", "itemC", "itemD"],
            "category": ["X", "Y", "X", "Z"],
            "price": [19.99, 29.99, 15.50, 45.00],
            "in_stock": [True, True, False, True],
        }
    )


@pytest.fixture
def sample_parquet_df() -> pl.DataFrame:
    """Provides a sample Parquet-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "timestamp": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"],
            "user_id": [101, 102, 101, 103],
            "event_type": ["login", "purchase", "logout", "login"],
            "duration_sec": [120, 45, 10, 90],
            "value": [0.0, 99.99, 0.0, 49.50],
        }
    )


# --- Task 6.1.9: Temporary File Fixtures ---


@pytest.fixture
def temp_config_file(tmp_path):
    """Factory fixture to create temporary config files for testing.

    Usage:
        def test_something(temp_config_file):
            config_path = temp_config_file("test.yaml", "data_sources: []")
            # Use config_path in test
    """

    def _create_config(filename: str, content: str) -> Path:
        """Create a temporary config file with given content."""
        config_path = tmp_path / filename
        config_path.write_text(content)
        return config_path

    return _create_config


@pytest.fixture
def temp_csv_file(tmp_path):
    """Factory fixture to create temporary CSV files for testing.

    Usage:
        def test_something(temp_csv_file):
            df = pl.DataFrame({"col1": [1, 2], "col2": [3, 4]})
            csv_path = temp_csv_file("test.csv", df)
            # Use csv_path in test
    """

    def _create_csv(filename: str, dataframe: pl.DataFrame) -> Path:
        """Create a temporary CSV file from a DataFrame."""
        csv_path = tmp_path / filename
        dataframe.write_csv(csv_path)
        return csv_path

    return _create_csv


@pytest.fixture
def temp_json_file(tmp_path):
    """Factory fixture to create temporary JSON files for testing.

    Usage:
        def test_something(temp_json_file):
            data = {"key": "value"}
            json_path = temp_json_file("test.json", data)
            # Use json_path in test
    """

    def _create_json(filename: str, data: dict | list) -> Path:
        """Create a temporary JSON file from data."""
        json_path = tmp_path / filename
        with open(json_path, "w") as f:
            json.dump(data, f, indent=2)
        return json_path

    return _create_json


@pytest.fixture
def temp_parquet_file(tmp_path):
    """Factory fixture to create temporary Parquet files for testing.

    Usage:
        def test_something(temp_parquet_file):
            df = pl.DataFrame({"col1": [1, 2], "col2": [3, 4]})
            parquet_path = temp_parquet_file("test.parquet", df)
            # Use parquet_path in test
    """

    def _create_parquet(filename: str, dataframe: pl.DataFrame) -> Path:
        """Create a temporary Parquet file from a DataFrame."""
        parquet_path = tmp_path / filename
        dataframe.write_parquet(parquet_path)
        return parquet_path

    return _create_parquet


# --- Task 6.1.10: Registry Cleanup Fixture ---


@pytest.fixture
def registry_cleanup():
    """Fixture to isolate metric registry state between tests.

    Saves the current registry state before the test and restores it after,
    preventing test pollution from custom metric registrations.

    Usage:
        def test_custom_metric(registry_cleanup):
            # Register custom metric
            # Test will automatically clean up after
    """
    # Import here to avoid circular dependencies
    from heldtospec.registry import _REGISTRY

    # Save current state
    original_registry = _REGISTRY.copy()

    # Yield control to test
    yield

    # Restore original state after test
    _REGISTRY.clear()
    _REGISTRY.update(original_registry)


# --- Task 19.18.3: Common Scenario Test Fixtures ---


@pytest.fixture
def sample_df_with_nulls() -> pl.DataFrame:
    """DataFrame with various null patterns for completeness testing."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "required_field": ["a", "b", None, "d", "e"],
            "optional_field": [None, None, "x", "y", None],
            "numeric_with_null": [1.0, None, 3.0, None, 5.0],
            "all_null": [None, None, None, None, None],
            "no_null": ["v1", "v2", "v3", "v4", "v5"],
        }
    )


@pytest.fixture
def sample_df_for_aggregation() -> pl.DataFrame:
    """DataFrame with groups suitable for aggregation testing."""
    return pl.DataFrame(
        {
            "group_a": ["X", "X", "X", "Y", "Y", "Z"],
            "group_b": ["p", "p", "q", "p", "q", "p"],
            "value": [10, 20, 30, 40, 50, 60],
            "weight": [1.0, 2.0, 1.0, 1.5, 2.5, 1.0],
        }
    )


@pytest.fixture
def sample_df_time_series() -> pl.DataFrame:
    """DataFrame with time series data for temporal testing."""
    return pl.DataFrame(
        {
            "timestamp": pl.date_range(
                pl.date(2024, 1, 1), pl.date(2024, 1, 10), eager=True
            ),
            "metric_value": [100, 102, 98, 105, 110, 108, 115, 112, 120, 118],
            "category": ["A", "A", "A", "B", "B", "A", "B", "A", "B", "A"],
        }
    )


@pytest.fixture
def sample_df_with_duplicates() -> pl.DataFrame:
    """DataFrame with duplicate rows for uniqueness testing."""
    return pl.DataFrame(
        {
            "key_col": ["a", "b", "a", "c", "b", "a"],
            "value_col": [1, 2, 1, 3, 2, 4],  # a:1 appears twice
            "other": ["x", "y", "x", "z", "y", "w"],
        }
    )


@pytest.fixture
def sample_df_with_outliers() -> pl.DataFrame:
    """DataFrame with outliers for statistical testing."""
    return pl.DataFrame(
        {
            "id": list(range(1, 12)),
            "normal_values": [
                10,
                12,
                11,
                13,
                12,
                11,
                10,
                12,
                11,
                1000,
                -500,
            ],  # Last two are outliers
            "category": ["A"] * 5 + ["B"] * 6,
        }
    )


@pytest.fixture
def sample_config_minimal() -> dict:
    """Minimal valid configuration dictionary."""
    return {
        "data_sources": [
            {"name": "test_source", "files": [{"alias": "main", "path": "test.csv"}]}
        ],
        "analysis_tasks": [
            {
                "name": "test_task",
                "dataset": "test_source",
                "view": "column_global",
                "default_metrics": ["row_count"],
            }
        ],
    }


@pytest.fixture
def sample_config_with_views() -> dict:
    """Configuration with multiple view strategies."""
    return {
        "data_sources": [
            {"name": "test_source", "files": [{"alias": "main", "path": "test.csv"}]}
        ],
        "analysis_tasks": [
            {
                "name": "global_task",
                "dataset": "test_source",
                "view": "global",
                "default_metrics": ["row_count"],
            },
            {
                "name": "column_task",
                "dataset": "test_source",
                "view": "column_global",
                "default_metrics": ["null_rate"],
            },
        ],
    }


@pytest.fixture
def mock_metric_result():
    """Factory for creating mock MetricResult objects."""
    from heldtospec.metric_result import MetricResult

    def _create(
        value: float | int | str | bool = 1.0,
        passed: bool = True,
        details: dict | None = None,
    ) -> MetricResult:
        return MetricResult(value=value, passed=passed, details=details or {})

    return _create


# --- Task 21.2.3/21.2.4: Hypothesis Strategies ---


_SAFE_NAME_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789_"


def _safe_name_strategy(
    min_size: int = 1, max_size: int = 12
) -> st.SearchStrategy[str]:
    """Strategy for safe identifiers used in config names."""
    return st.text(
        alphabet=_SAFE_NAME_ALPHABET,
        min_size=min_size,
        max_size=max_size,
    ).filter(lambda value: value[0].isalpha())


def _optional(strategy: st.SearchStrategy) -> st.SearchStrategy:
    """Allow None values in a base strategy."""
    return st.one_of(st.none(), strategy)


st_int_values = _optional(st.integers(min_value=-(2**31), max_value=2**31 - 1))
st_float_values = _optional(
    st.floats(
        allow_nan=False,
        allow_infinity=False,
        min_value=-1e6,
        max_value=1e6,
    )
)
st_string_values = _optional(
    st.text(
        min_size=0, max_size=50, alphabet=st.characters(blacklist_categories=("Cs",))
    )
)
st_bool_values = _optional(st.booleans())
st_date_values = _optional(
    st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 12, 31))
)
st_datetime_values = _optional(
    st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2030, 12, 31))
)


@st.composite
def st_column_spec(draw):
    """Generate a column specification for DataFrame strategies."""
    name = draw(_safe_name_strategy())
    kind = draw(st.sampled_from(["int", "float", "string", "bool", "date", "datetime"]))
    if kind == "int":
        strategy = st_int_values
    elif kind == "float":
        strategy = st_float_values
    elif kind == "string":
        strategy = st_string_values
    elif kind == "bool":
        strategy = st_bool_values
    elif kind == "date":
        strategy = st_date_values
    else:
        strategy = st_datetime_values

    return {"name": name, "strategy": strategy, "kind": kind}


@st.composite
def st_polars_dataframe(
    draw,
    min_rows: int = 1,
    max_rows: int = 50,
    min_cols: int = 1,
    max_cols: int = 6,
):
    """Generate a Polars DataFrame with bounded size and mixed column types."""
    row_count = draw(st.integers(min_value=min_rows, max_value=max_rows))
    columns = draw(
        st.lists(
            st_column_spec(),
            min_size=min_cols,
            max_size=max_cols,
            unique_by=lambda spec: spec["name"],
        )
    )

    data: dict[str, list] = {}
    for spec in columns:
        values = draw(
            st.lists(spec["strategy"], min_size=row_count, max_size=row_count)
        )
        data[spec["name"]] = values

    return pl.DataFrame(data)


@st.composite
def st_valid_config(draw):
    """Generate a minimal valid config dictionary."""
    source_name = draw(_safe_name_strategy())
    task_name = draw(_safe_name_strategy())
    file_alias = draw(_safe_name_strategy())

    config = {
        "data_sources": [
            {
                "name": source_name,
                "files": [
                    {
                        "alias": file_alias,
                        "path": "data/sample.csv",
                    }
                ],
            }
        ],
        "analysis_tasks": [
            {
                "name": task_name,
                "dataset": source_name,
                "view": "column_global",
                "default_metrics": ["row_count"],
            }
        ],
    }
    return config


@pytest.fixture(autouse=True)
def _restore_logging_state():
    """Undo any logging reconfiguration a test performs.

    Importing `heldtospec.log` sets `logger.propagate = False` and installs its own
    handler - at module scope, not in `configure_logging`, which is why nothing
    has to call anything for this to happen. That is correct for the CLI
    - it stops double-logging through root - and poisonous for a test session:
    `caplog` attaches to the *root* logger, so once a test has run the CLI's
    logging setup, every later test asserting on a warning sees nothing and
    fails on an assertion about a message that was in fact emitted.

    The failures were order-dependent, which is why they looked mysterious: 38 of
    them under `-p no:randomly` locally, a different 4 under the random ordering
    CI uses, and every one of them passing when run alone. Restoring state per
    test fixes the whole class rather than whichever test happened to be the
    poisoner today.
    """
    heldtospec_logger = logging.getLogger("heldtospec")
    root = logging.getLogger()
    saved = (
        heldtospec_logger.handlers[:],
        heldtospec_logger.propagate,
        heldtospec_logger.level,
        heldtospec_logger.disabled,
        root.handlers[:],
        root.level,
    )
    # Force propagation *on* rather than merely restoring it. Test modules are
    # all imported during collection, so a module-level call to
    # `configure_logging` sets `propagate = False` before any fixture runs -
    # and a fixture that only saves-and-restores then faithfully preserves the
    # broken state. `caplog` attaches to the root logger, so without
    # propagation its `.text` is empty and every warning assertion fails.
    # Both of these are forced, not merely restored. A save-and-restore fixture
    # preserves whatever state it first observed, and by the time any fixture
    # runs the damage is already done - test modules are all imported during
    # collection, and importing `heldtospec.log` is enough. Verified directly:
    # `propagate` is True before the import and False after.
    #
    # Measured across a full run: `propagate` was False and, more subtly, the
    # logger's own level had been raised to 40 (ERROR). A WARNING record is
    # dropped at the logger before it can propagate anywhere, so `caplog.text`
    # came back empty and 35 assertions about warnings that *were* emitted
    # failed. Level and propagation both have to be permissive; `caplog` and its
    # `at_level` then decide what is actually captured.
    heldtospec_logger.propagate = True
    heldtospec_logger.setLevel(logging.DEBUG)
    heldtospec_logger.disabled = False
    try:
        yield
    finally:
        (
            heldtospec_logger.handlers[:],
            heldtospec_logger.propagate,
            heldtospec_logger.level,
            heldtospec_logger.disabled,
            root.handlers[:],
            root.level,
        ) = saved
