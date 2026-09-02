from datetime import datetime

import polars as pl
import pytest

from heldtospec.config import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.scopes.strategies import WindowedScope, WindowedScopeOptions


def test_windowed_strategy_rejects_a_non_temporal_timestamp_column():
    frame = pl.LazyFrame({"event_time": ["2026-01-01"], "value": [1]})
    task = AnalysisTask(
        name="invalid_window",
        data_source_name="ds",
        scope="windowed",
        scope_options={"timestamp_col": "event_time", "window_size": "1d"},
    )
    options = WindowedScopeOptions(timestamp_col="event_time", window_size="1d")

    with pytest.raises(
        ConfigError,
        match="timestamp_col 'event_time' must be Date or Datetime, got String",
    ):
        list(WindowedScope().generate_slices(frame, task, options))


def test_windowed_strategy_generation():
    # Data: 2023-01-01 10:00 to 2023-01-01 14:00
    # 10:00, 11:00, 12:00, 13:00, 14:00
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 11, 0),
                datetime(2023, 1, 1, 12, 0),
                datetime(2023, 1, 1, 13, 0),
                datetime(2023, 1, 1, 14, 0),
            ],
            "val": [1, 2, 3, 4, 5],
        }
    )

    task = AnalysisTask(
        name="test_windowed",
        data_source_name="ds",
        scope="windowed",
        scope_options={"timestamp_col": "ts", "window_size": "1h", "step": "1h"},
    )

    opts = WindowedScopeOptions(timestamp_col="ts", window_size="1h", step="1h")
    strategy = WindowedScope()

    slices = list(strategy.generate_slices(df, task, opts))

    # Range: 10:00 to 14:00.
    # Windows (1h, step 1h):
    # 1. 10:00 - 11:00 (contains 10:00)
    # 2. 11:00 - 12:00 (contains 11:00)
    # 3. 12:00 - 13:00 (contains 12:00)
    # 4. 13:00 - 14:00 (contains 13:00)
    # 5. 14:00 - 15:00 (contains 14:00)

    assert len(slices) == 5

    # Check first slice
    s0, m0 = slices[0]
    assert m0["window_start"] == datetime(2023, 1, 1, 10, 0)
    assert m0["window_end"] == datetime(2023, 1, 1, 11, 0)

    data0 = s0.collect()
    assert data0.height == 1
    assert data0["ts"][0] == datetime(2023, 1, 1, 10, 0)


def test_windowed_strategy_tumbling():
    # Window 2h, Step 2h
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 11, 0),
                datetime(2023, 1, 1, 12, 0),
            ]
        }
    )

    task = AnalysisTask(
        name="test_windowed",
        data_source_name="ds",
        scope="windowed",
        scope_options={"timestamp_col": "ts", "window_size": "2h"},
    )

    opts = WindowedScopeOptions(
        timestamp_col="ts", window_size="2h"
    )  # step defaults to window_size
    strategy = WindowedScope()

    slices = list(strategy.generate_slices(df, task, opts))

    # 10:00 - 12:00 (contains 10, 11)
    # 12:00 - 14:00 (contains 12)

    assert len(slices) == 2

    s0, _ = slices[0]
    assert s0.collect().height == 2

    s1, _ = slices[1]
    assert s1.collect().height == 1


def test_windowed_strategy_sliding():
    # Window 2h, Step 1h
    df = pl.LazyFrame(
        {
            "ts": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 1, 11, 0),
                datetime(2023, 1, 1, 12, 0),
            ]
        }
    )

    opts = WindowedScopeOptions(timestamp_col="ts", window_size="2h", step="1h")
    strategy = WindowedScope()
    task = AnalysisTask(
        name="t",
        data_source_name="d",
        scope="windowed",
        scope_options={},
    )

    slices = list(strategy.generate_slices(df, task, opts))

    # 1. 10-12 (10, 11)
    # 2. 11-13 (11, 12)
    # 3. 12-14 (12)

    assert len(slices) == 3
    assert slices[0][0].collect().height == 2
    assert slices[1][0].collect().height == 2
    assert slices[2][0].collect().height == 1
