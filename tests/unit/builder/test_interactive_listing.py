"""The interactive builder's list views must not reference fields that
don't exist.

"Manage Estimators" -> "List" rendered each task with `est.dataset` and
`est.view`. `AnalysisTask` has neither - `dataset` and `view` are input
aliases accepted when parsing config, not attribute names. The real fields are
`data_source_name` and `scope`, so the moment a user listed an estimator the
builder died with:

    AttributeError: 'AnalysisTask' object has no attribute 'dataset'

Nothing in the menu loop catches AttributeError, so it escaped
`run_interactive_builder` and took the session - and any unsaved work - with
it. The path is only reachable once at least one estimator exists, i.e. after
the user has done some work.

These drive the real menu loop with a scripted questionary rather than calling
the f-string directly, so the test fails if the loop stops reaching the line.
"""

import pytest

from quivra.builder import interactive
from quivra.config import RootConfig


class _Scripted:
    """Minimal questionary stand-in that replays scripted answers."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.printed: list[str] = []

    # questionary.select(...) / .confirm(...) / .path(...) return an object
    # whose .ask() yields the answer.
    def _next(self, *args, **kwargs):
        class _Q:
            def ask(_self):
                if not self.answers:
                    raise AssertionError("scripted answers exhausted")
                return self.answers.pop(0)

        return _Q()

    select = confirm = path = text = _next

    def print(self, message, style=None):
        self.printed.append(str(message))
        return None


@pytest.fixture
def scripted(monkeypatch):
    def _install(answers):
        fake = _Scripted(answers)
        monkeypatch.setattr(interactive, "questionary", fake)
        monkeypatch.setattr(interactive, "safe_print", lambda _result: None)
        return fake

    return _install


def _config_with_one_task():
    return RootConfig.model_validate(
        {
            "sources": [{"name": "d", "files": [{"alias": "main", "path": "d.csv"}]}],
            "validate": [
                {
                    "name": "my_task",
                    "dataset": "d",
                    "scope": "table",
                    "checks": ["row_count"],
                }
            ],
        }
    )


def test_listing_estimators_does_not_crash(scripted, monkeypatch):
    fake = scripted(
        [
            "Manage Estimators",  # main menu
            "List",  # estimator submenu
            "Exit Without Saving",  # main menu
            True,  # confirm discard
        ]
    )
    monkeypatch.setattr(interactive, "RootConfig", lambda: _config_with_one_task())

    interactive.run_interactive_builder(output_config_path=None)

    rendered = " ".join(fake.printed)
    assert "my_task" in rendered, f"estimator was never listed; printed: {fake.printed}"
    assert "dataset: d" in rendered
    assert "scope: table" in rendered


def test_listing_datasets_does_not_crash(scripted, monkeypatch):
    fake = scripted(
        [
            "Manage Datasets",
            "List",
            "Exit Without Saving",
            True,
        ]
    )
    monkeypatch.setattr(interactive, "RootConfig", lambda: _config_with_one_task())

    interactive.run_interactive_builder(output_config_path=None)

    rendered = " ".join(fake.printed)
    assert "d" in rendered
    assert "1 files" in rendered


def test_empty_config_lists_cleanly(scripted):
    """The empty case took a different branch and always worked; keep it so."""
    fake = scripted(
        [
            "Manage Estimators",
            "List",
            "Exit Without Saving",
            True,
        ]
    )
    interactive.run_interactive_builder(output_config_path=None)
    assert any("No estimators defined." in p for p in fake.printed)


def test_referenced_attributes_exist_on_the_model():
    """Guards the whole class of defect, not just the two names fixed."""
    from quivra.config import AnalysisTask, DataSourceDefinition

    for field in ("name", "data_source_name", "scope"):
        assert field in AnalysisTask.model_fields, f"AnalysisTask lost {field!r}"
    for field in ("name", "files", "join"):
        assert field in DataSourceDefinition.model_fields, (
            f"DataSourceDefinition lost {field!r}"
        )
