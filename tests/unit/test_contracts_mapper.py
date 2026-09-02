import pytest

from heldtospec.contracts.mapper import contract_to_checks, parse_duration
from heldtospec.contracts.models import (
    ColumnDefinition,
    ContractDefinition,
    FreshnessSLA,
    SchemaDefinition,
    SLADefinition,
)


def test_parse_duration():
    assert parse_duration("30s") == 30.0
    assert parse_duration("1m") == 60.0
    assert parse_duration("1h") == 3600.0
    assert parse_duration("1d") == 86400.0
    assert parse_duration("100") == 100.0

    with pytest.raises(ValueError):
        parse_duration("invalid")


def test_contract_to_checks_schema():
    contract = ContractDefinition(
        name="test",
        version="1.0",
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(name="id", type="Int64", nullable=False, unique=True),
                ColumnDefinition(
                    name="status", type="String", allowed_values=["active", "inactive"]
                ),
            ]
        ),
    )

    checks = contract_to_checks(contract, "my_dataset")

    assert len(checks) == 4

    # This test used to assert `metric.params["column"]`, which is what the
    # mapper did and what made every check run against every column: no metric
    # accepts a `column` parameter, so the runner dropped *all* parameters and
    # the constraint was evaluated dataset-wide. The column now scopes the
    # check rather than being handed to the metric.

    # Nullable check
    c1 = checks[0]
    assert c1.dataset == "my_dataset"
    assert c1.metric.name == "column_null_percentage"
    assert c1.column == "id"
    assert "column" not in c1.metric.params
    assert c1.expect.eq == 0.0

    # Unique check
    c2 = checks[1]
    assert c2.metric.name == "column_uniqueness_percentage"
    assert c2.column == "id"
    assert c2.expect.eq == 100.0

    # Allowed values check. The metric's parameter is `values`, and it returns
    # the count of values outside the list - so the expectation is 0, not 100.
    c3 = checks[2]
    assert c3.metric.name == "allowed_values"
    assert c3.column == "status"
    assert c3.metric.params["values"] == ["active", "inactive"]
    assert c3.expect.eq == 0.0

    # Declared column names and dtypes are verified as one table-level schema
    # check. They used to be documentation-only contract metadata.
    c4 = checks[3]
    assert c4.metric.name == "schema_match"
    assert c4.column is None
    assert c4.metric.params["expected_schema"] == {
        "id": "Int64",
        "status": "String",
    }
    assert c4.expect.eq == 1.0


def test_contract_to_checks_sla():
    contract = ContractDefinition(
        name="test",
        version="1.0",
        schema=SchemaDefinition(columns=[]),
        sla=SLADefinition(freshness=FreshnessSLA(max_age="24h", timestamp_column="ts")),
    )

    checks = contract_to_checks(contract, "my_dataset")

    assert len(checks) == 1
    c = checks[0]
    assert c.metric.name == "freshness_check"
    assert c.metric.params["timestamp_col"] == "ts"
    assert c.metric.params["max_age_seconds"] == 86400.0


# --- Regression tests for the checks_to_v1_config AttributeError ---
# checks_to_v1_config referenced `check.metrics`, a field that has never existed
# on CheckDefinition (its field is the singular `metric`), so it raised
# AttributeError for every contract producing a check - i.e. `heldtospec contract
# verify` was unusable. The tests in tests/cli/test_contract_verify.py @patch
# this function out entirely, so they passed regardless.

from pathlib import Path  # noqa: E402

from heldtospec.contracts.mapper import (  # noqa: E402
    CheckDefinition,
    ParameterizedMetric,
    checks_to_v1_config,
)


def test_single_string_metric():
    check = CheckDefinition(dataset="d", scope="each_column", metric="row_count")
    cfg = checks_to_v1_config([check], Path("data.csv"))

    assert len(cfg.analysis_tasks) == 1
    assert len(cfg.data_sources) == 1
    # The metric must actually reach the task. `metrics=` was silently dropped
    # by pydantic (the field is `default_metrics`), so tasks were built empty
    # and `contract verify` checked nothing while reporting success.
    assert cfg.analysis_tasks[0].default_metrics == ["row_count"]


def test_parameterized_metric():
    check = CheckDefinition(
        dataset="d",
        scope="each_column",
        metric=ParameterizedMetric(name="column_percentile", params={"percentile": 95}),
    )
    cfg = checks_to_v1_config([check], Path("data.csv"))

    assert len(cfg.analysis_tasks) == 1
    metrics = cfg.analysis_tasks[0].default_metrics
    assert len(metrics) == 1, "parameterized metric must reach the task"
    assert metrics[0].name == "column_percentile"


def test_multiple_checks_all_translate():
    checks = [
        CheckDefinition(dataset="d", scope="each_column", metric="row_count"),
        CheckDefinition(
            dataset="d", scope="each_column", metric="column_null_percentage"
        ),
    ]
    cfg = checks_to_v1_config(checks, Path("data.csv"))

    assert len(cfg.analysis_tasks) >= 1
    all_metrics = [m for t in cfg.analysis_tasks for m in t.default_metrics]
    assert "row_count" in all_metrics
    assert "column_null_percentage" in all_metrics


def test_empty_check_list_is_safe():
    cfg = checks_to_v1_config([], Path("data.csv"))
    assert cfg is not None


# --- Added by the contracts/mapper.py audit ---------------------------------
#
# Contract constraint checking was broken in four separate ways at once, and
# every one of them was invisible because the failures looked like data
# problems rather than mapper problems.
#
# 1. Each check named its column via a `column` metric parameter. No metric
#    accepts one, so the runner's "unexpected keyword argument" fallback re-ran
#    the metric with NO parameters at all - losing `pattern`, `values`,
#    `min_value` with it - and the check was applied to every column in the
#    dataset:
#
#      Threshold violation: column_uniqueness_percentage on other:
#        33.33333333333333 eq 100.0
#
#    for a contract that declared only `keycol` unique.
#
# 2. `allowed_values` takes `values`, not `allowed_values`.
# 3. `value_range` takes `min_value`/`max_value`, not `min_val`/`max_val`.
# 4. Both return the COUNT of offending values, not a percentage, so the
#    `eq=100.0` expectation (commented "returns % valid") could never hold.
#
# Net effect: data that fully satisfied its contract failed verification.


def _contract(**schema_kwargs):
    from heldtospec.contracts.models import (
        ColumnDefinition,
        ContractDefinition,
        SchemaDefinition,
    )

    return ContractDefinition(
        name="c",
        version="1.0",
        schema=SchemaDefinition(
            columns=[ColumnDefinition(**spec) for spec in schema_kwargs["columns"]]
        ),
        **{k: v for k, v in schema_kwargs.items() if k != "columns"},
    )


class TestChecksUseTheMetricsRealParameters:
    def test_every_parameter_name_is_accepted_by_its_metric(self):
        """The bug was parameter *names*, so compare against the signatures."""
        import inspect

        from heldtospec.contracts.mapper import contract_to_checks
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        registry = get_all_metrics()

        contract = _contract(
            columns=[
                {"name": "a", "type": "integer", "nullable": False, "unique": True},
                {"name": "b", "type": "string", "allowed_values": ["x", "y"]},
                {
                    "name": "c",
                    "type": "float",
                    "constraints": {"min": 0, "max": 10, "regex": None},
                },
                {"name": "d", "type": "string", "constraints": {"regex": "^[A-Z]+$"}},
            ]
        )
        for check in contract_to_checks(contract, "ds"):
            name = check.metric if isinstance(check.metric, str) else check.metric.name
            params = {} if isinstance(check.metric, str) else check.metric.params
            signature = inspect.signature(inspect.unwrap(registry[name]))
            accepted = set(signature.parameters)
            unknown = set(params) - accepted
            assert not unknown, f"{name} does not accept {sorted(unknown)}"

    def test_no_check_passes_column_as_a_metric_parameter(self):
        from heldtospec.contracts.mapper import contract_to_checks

        contract = _contract(
            columns=[{"name": "a", "type": "string", "allowed_values": ["x"]}]
        )
        for check in contract_to_checks(contract, "ds"):
            name = check.metric if isinstance(check.metric, str) else check.metric.name
            params = {} if isinstance(check.metric, str) else check.metric.params
            assert "column" not in params
            assert check.column == (None if name == "schema_match" else "a")


class TestExpectationsMatchWhatTheMetricReturns:
    def test_count_metrics_expect_zero(self):
        """`allowed_values` and `value_range` return a count of offenders."""
        from heldtospec.contracts.mapper import contract_to_checks

        contract = _contract(
            columns=[
                {"name": "a", "type": "string", "allowed_values": ["x"]},
                {"name": "b", "type": "float", "constraints": {"min": 0, "max": 1}},
            ]
        )
        for check in contract_to_checks(contract, "ds"):
            name = check.metric if isinstance(check.metric, str) else check.metric.name
            if name in ("allowed_values", "value_range"):
                assert check.expect.eq == 0.0, f"{name} expects {check.expect}"

    def test_percentage_metrics_expect_one_hundred(self):
        from heldtospec.contracts.mapper import contract_to_checks

        contract = _contract(
            columns=[{"name": "a", "type": "string", "constraints": {"regex": "^A$"}}]
        )
        regex = next(
            c
            for c in contract_to_checks(contract, "ds")
            if getattr(c.metric, "name", None) == "regex_match"
        )
        assert regex.expect.eq == 100.0


class TestPerColumnChecksAreScopedToTheirColumn:
    def test_the_task_names_the_column(self):
        from heldtospec.contracts.mapper import checks_to_v1_config, contract_to_checks

        contract = _contract(
            columns=[
                {"name": "keycol", "type": "integer", "unique": True},
                {"name": "other", "type": "string"},
            ]
        )
        config = checks_to_v1_config(contract_to_checks(contract, "ds"), "d.csv")
        task = config.analysis_tasks[0]
        assert task.scope == "each_column"
        assert task.columns is not None and "keycol" in task.columns
        assert not task.default_metrics, "the metric would run on every column"

    def test_a_table_level_check_is_not_column_scoped(self):
        from heldtospec.contracts.mapper import checks_to_v1_config, contract_to_checks
        from heldtospec.contracts.models import CompletenessSLA, SLADefinition

        contract = _contract(
            columns=[{"name": "a", "type": "integer"}],
            sla=SLADefinition(completeness=CompletenessSLA(min_rows=5)),
        )
        checks = contract_to_checks(contract, "ds")
        row_count = next(c for c in checks if c.metric == "row_count")
        assert row_count.column is None
        config = checks_to_v1_config([row_count], "d.csv")
        assert config.analysis_tasks[0].default_metrics == ["row_count"]


class TestTheSlaIsEnforced:
    def test_max_null_percentage_becomes_a_check(self):
        """It was documented as a commitment and enforced by nothing."""
        from heldtospec.contracts.mapper import contract_to_checks
        from heldtospec.contracts.models import CompletenessSLA, SLADefinition

        contract = _contract(
            columns=[{"name": "a", "type": "integer"}],
            sla=SLADefinition(completeness=CompletenessSLA(max_null_percentage=0.01)),
        )
        null_checks = [
            c
            for c in contract_to_checks(contract, "ds")
            if getattr(c.metric, "name", None) == "column_null_percentage"
        ]
        assert len(null_checks) == 1
        # The contract field is 0-1; the metric reports 0-100.
        assert null_checks[0].expect.max == 1.0
        assert null_checks[0].column == "a"

    def test_min_validity_says_out_loud_that_it_is_not_enforced(self, caplog):
        from heldtospec.contracts.mapper import contract_to_checks
        from heldtospec.contracts.models import QualitySLA, SLADefinition

        contract = _contract(
            columns=[{"name": "a", "type": "integer"}],
            sla=SLADefinition(quality=QualitySLA(min_validity=0.99)),
        )
        with caplog.at_level("WARNING"):
            contract_to_checks(contract, "ds")
        assert "NOT enforced" in caplog.text
