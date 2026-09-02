"""`heldtospec watch` must report what happened through its exit code.

`learn_baselines` and `show_status` returned None while `main.py` called
`sys.exit(0)` - the last two of seven dispatch sites that discarded their
handler's result. So "no history to learn from" reported success, and a script
running `watch learn` before `watch run` had no way to tell that nothing was
learned and the later comparison would find nothing.

Bare `heldtospec watch` also fell past the dispatch into the main pipeline path and
reported `-c/--config required for pipeline execution` - an error about a flag
the user never asked for - because its subparsers lacked `required=True`.
"""

import argparse
import json

import pytest

from heldtospec.cli.watch import learn_baselines, show_status
from heldtospec.errors import ExitCode


def _learn_args(history_dir, min_samples=10):
    return argparse.Namespace(history_dir=str(history_dir), min_samples=min_samples)


def _write_history(directory, *, count, metric="row_count", value=lambda i: 100 + i):
    directory.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "dataset": "d",
            "task_name": "t",
            "metric": metric,
            "column": None,
            "value": value(i),
        }
        for i in range(count)
    ]
    (directory / "run.json").write_text(json.dumps(rows), encoding="utf-8")


@pytest.fixture(autouse=True)
def isolated_baselines(tmp_path, monkeypatch):
    """Keep the real ~/.heldtospec/baselines out of these tests."""
    import heldtospec.cli.watch as watch_mod
    from heldtospec.anomaly.baseline import BaselineStore

    store = BaselineStore(storage_path=str(tmp_path / "baselines"))
    monkeypatch.setattr(watch_mod, "BaselineStore", lambda *a, **k: store)
    return store


class TestLearnReportsFailure:
    def test_a_missing_history_directory_fails(self, tmp_path):
        result = learn_baselines(_learn_args(tmp_path / "nope"))
        assert result == ExitCode.CONFIG_ERROR

    def test_an_empty_history_directory_fails(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        assert learn_baselines(_learn_args(empty)) == ExitCode.CONFIG_ERROR

    def test_unusable_values_fail(self, tmp_path):
        junk = tmp_path / "junk"
        junk.mkdir()
        (junk / "run.json").write_text(
            json.dumps(
                [
                    {
                        "dataset": "d",
                        "task_name": "t",
                        "metric": "m",
                        "value": "not a number",
                    }
                ]
            ),
            encoding="utf-8",
        )
        assert learn_baselines(_learn_args(junk)) == ExitCode.CONFIG_ERROR

    def test_learning_succeeds_with_enough_samples(self, tmp_path):
        """The risk of these checks is failing runs that were fine."""
        history = tmp_path / "hist"
        _write_history(history, count=12)
        assert learn_baselines(_learn_args(history)) == ExitCode.SUCCESS


class TestTheReasonIsNamed:
    def test_insufficient_samples_says_so(self, tmp_path, caplog):
        """My first version blamed "no usable numeric values" for this."""
        history = tmp_path / "few"
        _write_history(history, count=8)

        result = learn_baselines(_learn_args(history, min_samples=10))
        assert result == ExitCode.CONFIG_ERROR
        assert "min-samples" in caplog.text

    def test_unusable_values_say_so(self, tmp_path, caplog):
        junk = tmp_path / "junk2"
        junk.mkdir()
        (junk / "run.json").write_text(
            json.dumps(
                [{"dataset": "d", "task_name": "t", "metric": "m", "value": None}]
            ),
            encoding="utf-8",
        )
        learn_baselines(_learn_args(junk))
        assert "no usable" in caplog.text.lower()


class TestStatus:
    def test_status_succeeds_with_no_baselines(self, tmp_path):
        """Nothing learned yet is a legitimate state, not a failure."""
        assert show_status(argparse.Namespace()) == ExitCode.SUCCESS

    def test_status_succeeds_after_learning(self, tmp_path):
        history = tmp_path / "hist"
        _write_history(history, count=12)
        learn_baselines(_learn_args(history))
        assert show_status(argparse.Namespace()) == ExitCode.SUCCESS


def test_watch_requires_a_subcommand():
    """Bare `heldtospec watch` used to report a pipeline flag error instead."""
    from heldtospec.cli.parser import create_parser

    parser = create_parser()
    subparsers = next(
        a.choices for a in parser._actions if a.choices and hasattr(a.choices, "items")
    )
    watch = subparsers["watch"]
    watch_sub = next(
        a
        for a in watch._actions
        if getattr(a, "choices", None) and hasattr(a.choices, "items")
    )
    assert watch_sub.required, (
        "watch subcommand is optional; bare `watch` falls through"
    )
