import time

import polars as pl
import pytest

from heldtospec.scopes.helpers import vertical_iter

# ScopeSpec doesn't exist, vertical_iter takes args directly


def test_scope_iteration_performance():
    """
    Performance regression test for scope iteration.
    Iterates over a dataframe with 100 partitions.
    """
    # 1. Setup Data: 1M rows, 100 groups (partition_col)
    n_rows = 1_000_000
    n_groups = 100

    # Create distinct values for the grouping column
    groups = [f"group_{i}" for i in range(n_groups)]
    repeats = n_rows // n_groups

    df = pl.DataFrame(
        {"category": groups * repeats, "value": range(n_rows), "other": [1.0] * n_rows}
    )

    lf = df.lazy()

    # 2. Iterate using vertical_iter
    id_col = "category"
    order_col = "value"

    # 3. Measure Execution Time
    start_time = time.time()

    count = 0
    # vertical_iter yields (group_lf, metadata); this test only measures iteration cost.
    for _group_lf, _meta in vertical_iter(lf, id_col, order_col):
        count += 1

    end_time = time.time()
    duration = end_time - start_time

    # 4. Assertions
    assert count == n_groups

    print(
        f"Scope iteration over {n_rows} rows / {n_groups} groups took {duration:.4f}s"
    )

    if duration > 5.0:
        pytest.warns(UserWarning, match=f"Scope iteration too slow: {duration:.4f}s")
