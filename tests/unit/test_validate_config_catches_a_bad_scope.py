"""`--validate-config` must catch what the run would call a config error.

Sweeping malformed configs through `heldtospec -c ... --validate-config` found nine
of ten rejected cleanly with exit 1 and no traceback. The tenth passed:

    validate:
      - {name: t, dataset: m, scope: no_such_scope, checks: [row_count]}

    --validate-config -> exit 0
    actual run        -> exit 1, "Unknown scope name: 'no_such_scope'."
                         printed under the banner "Configuration Error"

An unknown *metric* was already rejected here; an unknown *scope* was not,
though both are the same class of mistake. The command exists to find these
before any data is read, so a typo that only surfaces on the real run - after
loading - defeats the point of running it.

The dataset build and metric registry are mocked, as in `test_cli_validate.py`:
this is about the scope check, and letting `validate_config` reach real
ingestion costs ~15s per case.
"""

from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition, RootConfig
from heldtospec.registry import MetricMetadata
from heldtospec.scopes.strategies import ALL_SCOPES
from heldtospec.validator import validate_config


def _config(scope: str, metrics: list[str] | None = None) -> RootConfig:
    return RootConfig(
        datasets=[DataSourceDefinition(name="ds1", files=[])],
        analysis_tasks=[
            AnalysisTask(
                name="t",
                dataset="ds1",
                default_metrics=metrics or ["metric1"],
                scope=scope,
            )
        ],
    )


@pytest.fixture
def stubbed_registry():
    """A dataset that builds and one known metric, so only the scope varies."""
    frame = MagicMock()
    frame.collect_schema.return_value = pl.Schema({"col1": pl.Int64})
    metadata = MetricMetadata(
        callable=MagicMock(), name="metric1", description="Test metric"
    )
    with (
        patch("heldtospec.validator.build_dataset", return_value=frame),
        patch(
            "heldtospec.validator.get_all_metrics",
            return_value={"metric1": MagicMock()},
        ),
        patch("heldtospec.validator.get_metric_metadata", return_value=metadata),
    ):
        yield


def _unknown_scope_errors(report):
    """Errors about the scope *name*, not about its options.

    Ten scopes require options - `correlation` needs `predictor_cols`, for
    instance - so a task naming one with no options is legitimately invalid
    once options are validated too. That is a different complaint from "this
    scope does not exist", and this check is about the latter.
    """
    return [
        e
        for e in report.errors
        if "scope" in (e.context or {}) and "Unknown scope name" in e.message
    ]


def test_an_unknown_scope_is_rejected(stubbed_registry):
    report = validate_config(_config("no_such_scope"))

    assert report.summary.status != "passed"
    messages = " ".join(e.message for e in report.errors)
    assert "no_such_scope" in messages
    # The run's own error lists what is available; validation should too,
    # or the user has to run the pipeline to find out what to write instead.
    assert "each_column" in messages


def test_a_near_miss_gets_a_suggestion(stubbed_registry):
    report = validate_config(_config("each_colum"))

    assert report.summary.status != "passed"
    suggestions = " ".join(e.suggestion or "" for e in report.errors)
    assert "each_column" in suggestions


@pytest.mark.parametrize("scope", sorted(ALL_SCOPES))
def test_every_registered_scope_is_accepted(scope, stubbed_registry):
    """Guard: the check must reject only names that are genuinely unknown.

    Parametrised over the registry rather than a list repeated here, so an
    alias or a scope plugin added later is covered without editing this file,
    and a check that wrongly rejected a real scope cannot pass by omission.
    """
    assert _unknown_scope_errors(validate_config(_config(scope))) == [], (
        f"{scope} is registered but validation called its name unknown"
    )


def test_a_wholly_valid_config_still_passes(stubbed_registry):
    """Without this the assertions above could hold on a validator that
    rejected everything."""
    assert validate_config(_config("table")).summary.status == "passed"


def test_a_bad_scope_does_not_mask_a_bad_metric(stubbed_registry):
    """Validation collects issues rather than stopping at the first.

    Fixing one error per run is the failure mode a report exists to avoid.
    """
    report = validate_config(_config("no_such_scope", metrics=["no_such_metric"]))
    messages = " ".join(e.message for e in report.errors)

    assert report.summary.status != "passed"
    assert "no_such_scope" in messages
    assert "no_such_metric" in messages


def test_a_scope_missing_a_required_option_is_rejected(stubbed_registry):
    """`--validate-config` checks scope *options*, not just the scope name.

    A `correlation` task needs `predictor_cols` and `target_cols`. Without
    them - and with an unknown option in their place - this passed with exit 0
    and failed only on the real run:

        Invalid 'scope_options' for 'correlation' scope in task 't'.
        Details: 2 validation errors for PredictorTargetCorrelationScopeOptions

    which is the most expensive moment to learn of it, after every source is
    loaded. The check calls the scope's own options model, the same one
    `planning.py` uses, so the two cannot disagree about what is valid.
    """
    config = _config("correlation")
    config.analysis_tasks[0].scope_options = {"bogus_option": ["a"]}

    report = validate_config(config)
    messages = " ".join(e.message for e in report.errors)

    assert report.summary.status != "passed"
    assert "scope_options" in messages, messages


def test_valid_scope_options_are_accepted(stubbed_registry):
    """Guard: the check above must not reject every options block."""
    config = _config("correlation")
    config.analysis_tasks[0].scope_options = {
        "predictor_cols": ["a"],
        "target_cols": ["b"],
    }

    scope_errors = [
        e for e in validate_config(config).errors if "scope" in (e.context or {})
    ]
    assert scope_errors == [], scope_errors
