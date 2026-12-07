"""Every exception's optional context, and the guard that decides it appears.

Twenty-two exception classes in `errors.py` take optional context -- which
config file, which line, which metric, which bucket, which threshold -- and
fold it into `details`. That dictionary is what reaches the CLI error panel,
the JSON envelope and the logs, so it is the difference between "metric
failed" and "column_mean failed on `orders.total` against a threshold of 0.95".

Every one of those constructors is the same three lines:

    details = kwargs.pop("details", {})
    if field is not None:
        details["field"] = field

and mutation left thirteen of those guards alive. Removing a `not` inverts the
contract exactly: the key is written when the caller supplied nothing, and
omitted when they supplied something. Nothing raises. An error simply arrives
carrying `{"line": None}` instead of the line number it was constructed with,
and the panel prints a message with no location.

So each field is asserted in **both** directions -- present with its value when
supplied, and absent entirely when not. Absent, rather than present-and-None,
is the contract that matters: a consumer doing `if "line" in details` behaves
differently from one doing `if details.get("line")`, and both exist.

The table is checked for exhaustiveness against the module, so an exception
added with context and no row fails here rather than going unexercised. That
is the mode that produced this file: the constructors were written, the
behaviour was obvious, and nobody wrote it down.
"""

from __future__ import annotations

import inspect
import re

import pytest

from heldtospec import errors

#: (exception, kwargs, {details key: expected value}).
#:
#: Expected values are predicted from the contract in the source, not read
#: back from a run: `connection_string` is masked, `parameter_value` is
#: `repr`'d, `config_path` and `source` are stringified, and `seconds` lands
#: under `timeout_seconds`. Those four are the reason this is a table rather
#: than a loop over parameter names.
CASES: list[tuple[type[Exception], dict, dict]] = [
    (
        errors.ConfigError,
        {"config_path": "/etc/c.yaml"},
        {"config_path": "/etc/c.yaml"},
    ),
    (errors.ConfigError, {"field": "sources"}, {"field": "sources"}),
    (errors.ConfigParseError, {"line": 12}, {"line": 12}),
    (errors.ConfigParseError, {"column": 4}, {"column": 4}),
    (
        errors.DataIngestError,
        {"source": "orders.parquet"},
        {"source": "orders.parquet"},
    ),
    (errors.DataJoinError, {"left_source": "a"}, {"left_source": "a"}),
    (errors.DataJoinError, {"right_source": "b"}, {"right_source": "b"}),
    (errors.DataJoinError, {"join_keys": ["id"]}, {"join_keys": ["id"]}),
    (
        errors.MetricError,
        {"metric_name": "column_mean"},
        {"metric_name": "column_mean"},
    ),
    (errors.MetricError, {"column": "total"}, {"column": "total"}),
    (
        errors.MetricParameterError,
        {"parameter_name": "threshold"},
        {"parameter_name": "threshold"},
    ),
    (
        errors.MetricParameterError,
        {"parameter_value": {"a": 1}},
        {"parameter_value": "{'a': 1}"},
    ),
    (errors.MetricTimeoutError, {"timeout_seconds": 30.0}, {"timeout_seconds": 30.0}),
    (errors.OutputError, {"output_type": "slack"}, {"output_type": "slack"}),
    (errors.OutputError, {"destination": "#alerts"}, {"destination": "#alerts"}),
    (
        errors.PluginCompatibilityError,
        {"required_version": ">=1.0"},
        {"required_version": ">=1.0"},
    ),
    (
        errors.PluginCompatibilityError,
        {"current_version": "0.9"},
        {"current_version": "0.9"},
    ),
    (errors.PluginError, {"plugin_name": "acme"}, {"plugin_name": "acme"}),
    (errors.PluginError, {"entry_point": "acme:main"}, {"entry_point": "acme:main"}),
    (errors.QueryExecutionError, {"query": "SELECT 1"}, {"query": "SELECT 1"}),
    (errors.RemoteSourceError, {"url": "https://h/x"}, {"url": "https://h/x"}),
    (errors.RemoteSourceError, {"status_code": 404}, {"status_code": 404}),
    (
        errors.ResourceExhaustedError,
        {"resource_type": "memory"},
        {"resource_type": "memory"},
    ),
    (errors.RetryExhaustedError, {"attempts": 3}, {"attempts": 3}),
    (errors.S3Error, {"bucket": "b"}, {"bucket": "b"}),
    (errors.S3Error, {"key": "k.parquet"}, {"key": "k.parquet"}),
    (errors.SchemaError, {"expected_columns": ["a"]}, {"expected_columns": ["a"]}),
    (errors.SchemaError, {"actual_columns": ["b"]}, {"actual_columns": ["b"]}),
    (errors.ScopeError, {"scope_type": "each_column"}, {"scope_type": "each_column"}),
    (
        errors.ScopeIterationError,
        {"partition_key": "2026-01"},
        {"partition_key": "2026-01"},
    ),
    (errors.ThresholdViolationError, {"actual_value": 0.9}, {"actual_value": 0.9}),
    (errors.ThresholdViolationError, {"threshold": 0.95}, {"threshold": 0.95}),
    (errors.ThresholdViolationError, {"operator": "min"}, {"operator": "min"}),
    (errors.TimeoutExpiredError, {"seconds": 5.0}, {"timeout_seconds": 5.0}),
    (errors.TimeoutExpiredError, {"operation": "collect"}, {"operation": "collect"}),
    (errors.ValidationError, {"failed_checks": 2}, {"failed_checks": 2}),
    (errors.ValidationError, {"total_checks": 7}, {"total_checks": 7}),
]

#: Handled in their own tests, because the value does not arrive in `details`
#: unchanged: one is masked, and one is not a detail at all.
SPECIAL = {
    (errors.DatabaseConnectionError, "connection_string"),
    (errors.RetryExhaustedError, "last_error"),
}


def _ids(case) -> str:
    exception, kwargs, _ = case
    return f"{exception.__name__}.{next(iter(kwargs))}"


class TestContextThatWasSupplied:
    @pytest.mark.parametrize("case", CASES, ids=_ids)
    def test_it_reaches_details_under_its_documented_key(self, case):
        exception, kwargs, expected = case

        error = exception("boom", **kwargs)

        for key, value in expected.items():
            assert error.details[key] == value


class TestContextThatWasNot:
    @pytest.mark.parametrize("case", CASES, ids=_ids)
    def test_the_key_is_absent_rather_than_none(self, case):
        """`if "line" in details` and `if details.get("line")` behave
        differently, and both are written. Omitted is the contract."""
        exception, _kwargs, expected = case

        error = exception("boom")

        for key in expected:
            assert key not in error.details, (
                f"{exception.__name__} wrote {key!r} without being given it"
            )

    @pytest.mark.parametrize("case", CASES, ids=_ids)
    def test_an_error_with_no_context_has_empty_details(self, case):
        exception, _kwargs, _expected = case

        assert exception("boom").details == {}


class TestTheTableIsExhaustive:
    """An exception added with context and no row would go unexercised."""

    @staticmethod
    def _classes_that_fold_context() -> dict[type, set[str]]:
        found: dict[type, set[str]] = {}
        for obj in vars(errors).values():
            if not (isinstance(obj, type) and issubclass(obj, Exception)):
                continue
            if obj.__module__ != errors.__name__:
                continue
            initialiser = obj.__dict__.get("__init__")
            if initialiser is None:
                continue
            source = inspect.getsource(initialiser)
            if "details[" not in source:
                continue
            found[obj] = {
                parameter
                for parameter in inspect.signature(initialiser).parameters
                if parameter not in ("self", "message", "kwargs")
            }
        return found

    def test_the_scan_finds_something(self):
        """Guard: an empty scan makes the two tests below vacuous."""
        assert len(self._classes_that_fold_context()) >= 20

    def test_every_context_field_in_the_module_has_a_row(self):
        tabulated = {(exception, next(iter(kwargs))) for exception, kwargs, _ in CASES}
        tabulated |= SPECIAL

        missing = {
            (exception.__name__, field)
            for exception, fields in self._classes_that_fold_context().items()
            for field in fields
            if (exception, field) not in tabulated
        }

        assert not missing, f"exception context with no test: {sorted(missing)}"

    def test_no_row_names_a_field_that_is_gone(self):
        """The mirror: a row kept after its parameter was removed would fail
        loudly at construction, but a row for a *renamed* one would quietly
        stop testing the field it was written for."""
        real = self._classes_that_fold_context()

        for exception, kwargs, _ in CASES:
            field = next(iter(kwargs))
            assert field in real.get(exception, set()), (
                f"{exception.__name__} no longer takes {field!r}"
            )


class TestTheContextThatIsTransformedOnTheWayIn:
    """Four fields are not carried through as given, and each transformation
    is the reason its guard cannot be tested by the table above."""

    def test_a_connection_string_is_masked_and_renamed(self):
        error = errors.DatabaseConnectionError(
            "no route", connection_string="postgresql://me:hunter2@db:5432/app"
        )

        assert "hunter2" not in error.details["connection"]
        assert "db" in error.details["connection"], "the host still identifies it"
        assert "connection_string" not in error.details

    def test_a_parameter_value_is_repr_not_str(self):
        """`repr` so that `"5"` and `5` are distinguishable in the message --
        which is the whole point of reporting the value that was rejected."""
        assert (
            errors.MetricParameterError("bad", parameter_value="5").details[
                "parameter_value"
            ]
            == "'5'"
        )
        assert (
            errors.MetricParameterError("bad", parameter_value=5).details[
                "parameter_value"
            ]
            == "5"
        )

    def test_a_path_is_stringified(self):
        import pathlib

        error = errors.ConfigError("bad", config_path=pathlib.Path("/etc/c.yaml"))

        assert error.details["config_path"] == str(pathlib.Path("/etc/c.yaml"))
        assert isinstance(error.details["config_path"], str)

    def test_the_last_error_becomes_the_cause_rather_than_a_detail(self):
        """`RetryExhaustedError` is the one class whose extra argument is not
        context but the exception that ended the last attempt. It reaches
        `cause`, where a reader looks for a chained failure, rather than being
        stringified into `details` where it would lose its type.

        Found by the exhaustiveness check above on its first run, which is
        what that check is for.
        """
        cause = TimeoutError("upstream went away")

        error = errors.RetryExhaustedError("gave up", attempts=3, last_error=cause)

        assert error.cause is cause
        assert error.details == {"attempts": 3}
        assert "last_error" not in error.details

    def test_and_it_is_optional_like_everything_else(self):
        error = errors.RetryExhaustedError("gave up", attempts=3)

        assert error.cause is None

    def test_seconds_lands_under_the_name_the_reader_sees(self):
        """`TimeoutExpiredError(seconds=...)` reports `timeout_seconds`, the
        same key `MetricTimeoutError` uses, so a consumer reads one name."""
        assert errors.TimeoutExpiredError("slow", seconds=5.0).details == {
            "timeout_seconds": 5.0
        }
        assert errors.MetricTimeoutError("slow", timeout_seconds=5.0).details == {
            "timeout_seconds": 5.0
        }


class TestALongQueryIsTruncated:
    """The only context field with a size limit, and both sides of it."""

    def test_a_query_at_the_limit_is_kept_whole(self):
        query = "x" * 200

        assert errors.QueryExecutionError("bad", query=query).details["query"] == query

    def test_one_character_longer_is_truncated_and_says_so(self):
        query = "x" * 201

        stored = errors.QueryExecutionError("bad", query=query).details["query"]

        assert stored == "x" * 200 + "..."
        assert len(stored) == 203

    def test_a_short_query_is_untouched(self):
        assert errors.QueryExecutionError("bad", query="SELECT 1").details["query"] == (
            "SELECT 1"
        )


class TestDetailsPassedInDirectly:
    """`details=` is accepted alongside the named fields, and the base class
    keeps it. Dropping it loses every detail every exception carries."""

    def test_a_supplied_dictionary_survives(self):
        error = errors.HeldToSpecError("boom", details={"where": "here"})

        assert error.details == {"where": "here"}

    def test_it_merges_with_a_named_field(self):
        error = errors.MetricError(
            "boom", metric_name="column_mean", details={"where": "here"}
        )

        assert error.details == {"where": "here", "metric_name": "column_mean"}

    def test_no_details_at_all_is_an_empty_dictionary_not_none(self):
        """Every consumer indexes it, so it must always be a mapping."""
        assert errors.HeldToSpecError("boom").details == {}


def test_the_source_of_expected_keys_is_the_source(request):
    """The table's keys are predicted from the code, so predict them again
    here from the code rather than from a run, and compare.

    This is the check that would catch a row transcribed from output: if any
    expected key is not one the constructor actually writes, the table is
    recording behaviour rather than contract.
    """
    written: dict[str, set[str]] = {}
    for obj in vars(errors).values():
        if not (isinstance(obj, type) and issubclass(obj, Exception)):
            continue
        if obj.__module__ != errors.__name__:
            continue
        initialiser = obj.__dict__.get("__init__")
        if initialiser is None:
            continue
        source = inspect.getsource(initialiser)
        written[obj.__name__] = set(re.findall(r'details\["(\w+)"\]', source))

    for exception, _kwargs, expected in CASES:
        for key in expected:
            assert key in written[exception.__name__], (
                f"{exception.__name__} does not write details[{key!r}]"
            )
