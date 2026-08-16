"""Cancelling a checkbox prompt must abort, not select nothing.

`questionary`'s `.ask()` returns `None` when the user hits Ctrl-C. Four call
sites in `prompt_estimator` were written as::

    selected = checkbox_prompt.ask() or []
    if selected is None:
        return None

`None or []` is `[]`, so the guard on the very next line could never fire. A
cancel was silently reinterpreted as "the user selected nothing" and the
wizard carried on - most damagingly at the default-metrics prompt, where
Ctrl-C produced an estimator with no metrics at all rather than aborting.
"""

import pytest

from quivra.builder.steps import analysistask
from quivra.config import RootConfig


class _Script:
    """questionary stand-in; `None` in the script means the user cancelled."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.printed: list[str] = []

    def _next(self, *args, **kwargs):
        outer = self

        class _Q:
            def ask(self):
                if not outer.answers:
                    raise AssertionError("scripted answers exhausted")
                return outer.answers.pop(0)

        return _Q()

    select = confirm = path = text = checkbox = _next

    def print(self, message, style=None):
        self.printed.append(str(message))
        return None


@pytest.fixture
def config():
    return RootConfig.model_validate(
        {"sources": [{"name": "ds", "files": [{"alias": "m", "path": "d.csv"}]}]}
    )


@pytest.fixture
def script(monkeypatch):
    def _install(answers):
        from quivra.builder.steps import metrics as metrics_step

        fake = _Script(answers)
        monkeypatch.setattr(analysistask, "questionary", fake)
        # prompt_thresholds/prompt_metric_parameters live in a sibling module
        # with their own questionary import; without this the wizard escapes
        # into the real prompt and blocks on stdin.
        monkeypatch.setattr(metrics_step, "questionary", fake)
        monkeypatch.setattr(metrics_step, "safe_print", lambda _r: None)
        monkeypatch.setattr(analysistask, "safe_print", lambda _r: None)
        monkeypatch.setattr(
            analysistask, "_get_available_columns_for_estimator", lambda *_: ["a", "b"]
        )
        monkeypatch.setattr(
            analysistask, "get_all_metrics", lambda: {"row_count": object()}
        )
        return fake

    return _install


def test_cancelling_default_metrics_aborts(script, config):
    """The worst case: Ctrl-C here used to yield an estimator with no metrics."""
    script(
        [
            "my_est",  # name
            "ds",  # dataset
            "columns (Global Column Scope)",  # view
            None,  # default metrics -> CANCEL
        ]
    )
    assert analysistask.prompt_estimator(config) is None


def test_cancelling_group_by_aborts(script, config):
    script(
        [
            "my_est",
            "ds",
            "predictor_target_correlation (Impact Scope)",
            None,  # group-by columns -> CANCEL
        ]
    )
    assert analysistask.prompt_estimator(config) is None


def test_cancelling_predictors_aborts(script, config):
    script(
        [
            "my_est",
            "ds",
            "predictor_target_correlation (Impact Scope)",
            ["a"],  # group by
            None,  # predictors -> CANCEL
        ]
    )
    assert analysistask.prompt_estimator(config) is None


def test_cancelling_targets_aborts(script, config):
    script(
        [
            "my_est",
            "ds",
            "predictor_target_correlation (Impact Scope)",
            ["a"],  # group by
            ["a"],  # predictors
            None,  # targets -> CANCEL
        ]
    )
    assert analysistask.prompt_estimator(config) is None


def test_selecting_nothing_is_not_a_cancel(script, config):
    """The distinction the fix rests on: [] means "none", None means "abort".

    Without this, "fixing" the guard by aborting on falsy values would break
    the legitimate empty selection.
    """
    script(
        [
            "my_est",
            "ds",
            "columns (Global Column Scope)",
            [],  # default metrics: deliberately none
            False,  # define column rules? no
            False,  # define thresholds? no
        ]
    )
    task = analysistask.prompt_estimator(config)
    assert task is not None, "an empty selection must not abort the wizard"
    assert task.name == "my_est"
    assert task.default_metrics == []


def test_happy_path_still_builds_a_task(script, config):
    script(
        [
            "my_est",
            "ds",
            "columns (Global Column Scope)",
            ["row_count"],  # default metrics
            False,  # column rules? no
            False,  # thresholds? no
        ]
    )
    task = analysistask.prompt_estimator(config)
    assert task is not None
    assert task.data_source_name == "ds"
    assert task.scope == "columns"
    assert "row_count" in task.default_metrics
