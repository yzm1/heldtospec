"""`heldtospec diff` must produce the same output for the same input, every run.

`compare_stats` and `compare_schemas` iterated a `set` of column names, and set
iteration order for strings varies between *processes* because of hash
randomisation. So the same two files diffed twice listed their columns
differently:

    col_0,col_3,col_2,col_4,col_1,col_7,col_6,col_5
    col_0,col_6,col_7,col_5,col_4,col_3,col_2,col_1
    col_1,col_0,col_3,col_2,col_6,col_5,col_4,col_7

For a diff tool that is worse than untidy: `--format json` emitted its keys in
a new order each run, so committing a diff, or comparing two of them, showed
changes that were not there.

These tests run the comparison in subprocesses under different PYTHONHASHSEED
values - a single in-process run cannot observe the randomisation.
"""

import os
import subprocess
import sys

import polars as pl
import pytest

SEEDS = ["0", "1", "42", "12345"]

_STATS_SCRIPT = """
import polars as pl
from heldtospec.diff.stats import compare_stats
cols = {f"col_{i}": [float(i), float(i + 1)] for i in range(8)}
old = pl.DataFrame(cols)
new = pl.DataFrame({k: [v[0] + 1, v[1] + 1] for k, v in cols.items()})
print(",".join(compare_stats(old, new).column_diffs.keys()))
"""

_SCHEMA_SCRIPT = """
import polars as pl
from heldtospec.diff.schema import compare_schemas
old = pl.DataFrame({f"c{i}": [1] for i in range(8)})
new = pl.DataFrame({f"c{i}": ["x"] for i in range(8)})
print(",".join(c.column for c in compare_schemas(old, new).type_changes))
"""


def _run_under_seeds(script: str) -> set[str]:
    outputs = set()
    for seed in SEEDS:
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            env=env,
            timeout=180,
        )
        assert result.returncode == 0, result.stderr[-500:]
        outputs.add(result.stdout.strip().splitlines()[-1])
    return outputs


class TestColumnOrderIsStable:
    def test_stats_column_order_does_not_vary_between_processes(self):
        outputs = _run_under_seeds(_STATS_SCRIPT)
        assert len(outputs) == 1, f"column order varied across runs: {outputs}"

    def test_stats_follows_the_old_frames_column_order(self):
        outputs = _run_under_seeds(_STATS_SCRIPT)
        assert outputs.pop() == ",".join(f"col_{i}" for i in range(8))

    def test_schema_type_change_order_does_not_vary(self):
        outputs = _run_under_seeds(_SCHEMA_SCRIPT)
        assert len(outputs) == 1, f"type_changes order varied across runs: {outputs}"

    def test_schema_follows_the_old_frames_column_order(self):
        outputs = _run_under_seeds(_SCHEMA_SCRIPT)
        assert outputs.pop() == ",".join(f"c{i}" for i in range(8))


class TestZeroBaselinePercentages:
    """A flat 100.0 made three different changes indistinguishable."""

    @pytest.mark.parametrize("new_value", [1.0, 1e6], ids=["0-to-1", "0-to-a-million"])
    def test_growth_from_zero_is_not_reported_as_one_hundred_percent(self, new_value):
        import math

        from heldtospec.diff.stats import compare_stats

        diff = compare_stats(
            pl.DataFrame({"v": [0.0, 0.0]}), pl.DataFrame({"v": [new_value, new_value]})
        )
        mean = next(s for s in diff.column_diffs["v"].stats if s.metric == "mean")
        assert math.isinf(mean.pct_change), f"got {mean.pct_change}"
        assert mean.pct_change > 0

    def test_a_drop_from_zero_is_negative_infinity(self):
        import math

        from heldtospec.diff.stats import compare_stats

        diff = compare_stats(
            pl.DataFrame({"v": [0.0, 0.0]}), pl.DataFrame({"v": [-5.0, -5.0]})
        )
        mean = next(s for s in diff.column_diffs["v"].stats if s.metric == "mean")
        assert math.isinf(mean.pct_change) and mean.pct_change < 0

    def test_an_ordinary_change_is_still_a_real_percentage(self):
        """The risk of the fix is mangling the normal case."""
        from heldtospec.diff.stats import compare_stats

        diff = compare_stats(
            pl.DataFrame({"v": [10.0, 10.0]}), pl.DataFrame({"v": [20.0, 20.0]})
        )
        mean = next(s for s in diff.column_diffs["v"].stats if s.metric == "mean")
        assert mean.pct_change == 100.0

    def test_the_json_output_stays_valid(self):
        """Non-finite values must not become bare Infinity tokens."""
        import io
        import json

        from rich.console import Console

        from heldtospec.cli.diff_renderer import render_diff
        from heldtospec.diff.models import DiffResult
        from heldtospec.diff.schema import compare_schemas
        from heldtospec.diff.stats import compare_stats

        old = pl.DataFrame({"v": [0.0, 0.0]})
        new = pl.DataFrame({"v": [1e6, 1e6]})
        buf = io.StringIO()
        render_diff(
            DiffResult("a vs b", compare_schemas(old, new), compare_stats(old, new)),
            Console(file=buf, width=200, no_color=True),
            output_format="json",
        )
        text = buf.getvalue()
        doc = json.loads(
            text[text.index("{") :],
            parse_constant=lambda c: (_ for _ in ()).throw(
                ValueError(f"non-standard token: {c}")
            ),
        )
        mean = next(
            s
            for s in doc["stats_diff"]["column_diffs"]["v"]["stats"]
            if s["metric"] == "mean"
        )
        assert mean["pct_change"] == "Infinity"


class TestNoEmptyFieldsInTheJsonSchema:
    def test_column_diffs_expose_only_populated_fields(self):
        """`new_values` and `missing_values` were always [] - nothing in src/
        or tests/ ever wrote to them - but they were serialised for every
        column, advertising a shape a consumer could have built on."""
        import io
        import json

        from rich.console import Console

        from heldtospec.cli.diff_renderer import render_diff
        from heldtospec.diff.models import DiffResult
        from heldtospec.diff.schema import compare_schemas
        from heldtospec.diff.stats import compare_stats

        old = pl.DataFrame({"v": [1.0, 2.0, 3.0]})
        new = pl.DataFrame({"v": [1.0, 2.0, 9.0]})
        buf = io.StringIO()
        render_diff(
            DiffResult("a vs b", compare_schemas(old, new), compare_stats(old, new)),
            Console(file=buf, width=200, no_color=True),
            output_format="json",
        )
        text = buf.getvalue()
        doc = json.loads(text[text.index("{") :])
        assert set(doc["stats_diff"]["column_diffs"]["v"]) == {"column", "stats"}
