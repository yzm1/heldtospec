"""A corrupt file must not be indistinguishable from an empty one.

The evaluator decides a slice is empty with `select(pl.len())`, a row-count
fast path that never parses fields. For a CSV whose last record has an
unterminated quote, Polars returns 0 from that count -- and from `limit(1)`,
which also skips parsing -- while a real collect raises ComputeError.

So a truncated upload reached "produced no metric records; failing closed"
and exited 4 with no mention that the file was malformed, which is exactly
what a valid table with zero rows does. The two cases were the same message.

Failing closed is the existing contract and is unchanged: the run still
exits 4 either way. Only the diagnosis is new.
"""

import subprocess
import sys

import polars as pl

CONFIG = """version: "0.2"
sources:
  - name: src
    files:
      - alias: t
        path: {path}
validate:
  - name: chk
    dataset: src
    scope: table
    checks:
      - row_count
"""

DIAGNOSIS = "what a malformed file looks like"


def _run(tmp_path, csv_text: str) -> subprocess.CompletedProcess:
    tmp_path.mkdir(parents=True, exist_ok=True)
    csv = tmp_path / "in.csv"
    csv.write_text(csv_text)
    config = tmp_path / "c.yaml"
    config.write_text(CONFIG.format(path=csv))
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(config)],
        capture_output=True,
        text=True,
    )


def test_an_unterminated_quote_is_reported_as_malformed(tmp_path):
    result = _run(tmp_path, 'a\n"unterminated\n')

    assert DIAGNOSIS in result.stderr, result.stderr
    # The underlying parser error is carried through, not just a label.
    assert "unterminated" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_valid_empty_table_is_still_reported_as_empty(tmp_path):
    """Guard: a diagnosis printed for every empty slice would say nothing."""
    result = _run(tmp_path, "a,b\n")

    assert DIAGNOSIS not in result.stderr, result.stderr
    assert "empty data slice" in result.stderr.lower()


def test_both_cases_still_fail_closed(tmp_path):
    """The exit code is deliberately unchanged by the diagnosis."""
    malformed = _run(tmp_path / "a", 'a\n"unterminated\n')
    empty = _run(tmp_path / "b", "a,b\n")

    assert malformed.returncode == 4
    assert empty.returncode == 4


def test_the_row_count_fast_path_really_does_hide_this(tmp_path):
    """Guard: if Polars ever raises from the count, this test loses its point.

    The fix exists because three read paths disagree on the same file. If a
    future Polars makes them agree, the extra collect is dead weight and this
    says so rather than leaving it unexplained.
    """
    csv = tmp_path / "in.csv"
    csv.write_text('a\n"unterminated\n')
    lazy = pl.scan_csv(csv, ignore_errors=False)

    assert lazy.select(pl.len()).collect().item() == 0
    assert lazy.limit(1).collect().height == 0
    with pytest_raises_compute_error():
        lazy.collect()


def pytest_raises_compute_error():
    import pytest

    return pytest.raises(pl.exceptions.ComputeError)
