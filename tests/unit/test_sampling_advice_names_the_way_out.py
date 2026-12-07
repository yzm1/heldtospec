"""A sample larger than the data must say what to do about it.

A fixed `n` over data that varies in size is an ordinary monitoring setup, and
the day the table holds fewer rows than `n` the run dies with Polars' own
message:

    cannot take a larger sample than the total population when
    `with_replacement=false`

That names the one option which changes the statistics -- rows may repeat --
and neither of the two that do not. Someone reading it under time pressure
sets `with_replacement: true` and quietly starts sampling duplicates.

The message now says how many rows there actually are and lists all three
routes. A test drives each of them, so the advice cannot recommend something
that does not work.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import polars as pl
import pytest

from tests.conftest import isolated_env


@pytest.fixture
def workspace(tmp_path):
    pl.DataFrame({"a": [1, 2], "b": ["x", "y"]}).write_csv(tmp_path / "d.csv")
    return tmp_path


def _run(workspace, scope_options: str):
    config = workspace / "c.yaml"
    config.write_text(
        textwrap.dedent(f"""
        sources: [{{name: s, files: [{{alias: m, path: d.csv}}]}}]
        validate:
          - name: t
            dataset: s
            scope: sampled
            scope_options: {{{scope_options}}}
            checks: [row_count]
        """)
    )
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "c.yaml"],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="ERROR"),
        timeout=300,
    )


def test_the_message_says_how_short_the_data_is(workspace):
    output = _run(workspace, "n: 100000").stderr

    assert "has 2 row(s)" in output, output
    assert "asks for 100000" in output, output


def test_it_names_all_three_ways_out(workspace):
    output = _run(workspace, "n: 100000").stderr

    assert "fraction:" in output, output
    assert "lower `n`" in output, output
    assert "with_replacement: true" in output, output


@pytest.mark.parametrize(
    ("label", "options"),
    [
        ("fraction", "fraction: 0.5"),
        ("a smaller n", "n: 1"),
        ("with replacement", "n: 100000, with_replacement: true"),
    ],
)
def test_each_route_it_recommends_actually_works(workspace, label, options):
    """Advice that does not work is worse than none."""
    assert _run(workspace, options).returncode == 0, label


def test_no_advice_when_n_fits(workspace):
    """The note is for the one failure it explains, not every sampling error."""
    completed = _run(workspace, "n: 2")
    assert completed.returncode == 0
    assert "asks for" not in completed.stderr


def test_a_failure_before_the_data_is_read_still_reports(workspace):
    """`df_collected` is bound before the try, so a `.collect()` failure has a
    name to look at rather than raising NameError inside the handler."""
    from heldtospec.scopes.strategies.sampled import SampledScope

    class _Opts:
        n = 10
        fraction = None

    assert SampledScope._sampling_advice(_Opts(), None) == ""
