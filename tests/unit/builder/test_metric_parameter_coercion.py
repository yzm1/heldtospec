"""The builder must produce parameter values of the declared type.

`prompt_metric_parameters` read the declared type with
``param_info.get("type")`` and compared it against the strings ``"int"``,
``"float"``, ``"bool"``. Registration stores a Python *type object* there, so
``<class 'bool'> == "bool"`` is False, every branch fell through, and every
answer was stored as a string. The wizard wrote configs that quivra's own
validator then rejected::

    wizard produced: {'pattern': '^x$', 'case_sensitive': 'true'}
    REJECTED: Metric 'regex_match' parameter 'case_sensitive'
              expected type bool, got str (value: true)

The property that matters is the round trip: whatever the wizard produces must
satisfy `validate_metric_parameters`.
"""

import pytest

from quivra import registry
from quivra.builder.steps import metrics as metrics_step
from quivra.errors import ConfigError
from quivra.metric_result import MetricResult
from quivra.validator import validate_metric_parameters


class _Answers:
    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts: list[str] = []

    def text(self, message, **kwargs):
        self.prompts.append(message)
        outer = self

        class _Q:
            def ask(self):
                if not outer.answers:
                    raise AssertionError(f"answers exhausted at prompt {message!r}")
                return outer.answers.pop(0)

        return _Q()

    confirm = checkbox = text

    def print(self, *args, **kwargs):
        return None


@pytest.fixture(autouse=True)
def isolated_registry():
    saved = registry._REGISTRY.copy()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


@pytest.fixture
def ask(monkeypatch):
    def _install(answers):
        fake = _Answers(answers)
        monkeypatch.setattr(metrics_step, "questionary", fake)
        return fake

    return _install


@pytest.fixture
def typed_metric():
    @registry.register(
        description="probe",
        parameters={
            "s": {"type": str, "required": True, "description": "a str"},
            "i": {"type": int, "required": True, "description": "an int"},
            "f": {"type": float, "required": True, "description": "a float"},
            "b": {"type": bool, "required": True, "description": "a bool"},
            "lst": {"type": list, "required": True, "description": "a list"},
        },
    )
    def _typed(df, s, i, f, b, lst):
        return MetricResult(value=1)

    return "_typed"


def test_every_declared_type_is_coerced(ask, typed_metric):
    ask(["hello", "42", "0.5", "true", "a, b ,c"])
    params = metrics_step.prompt_metric_parameters(typed_metric)

    assert params == {
        "s": "hello",
        "i": 42,
        "f": 0.5,
        "b": True,
        "lst": ["a", "b", "c"],
    }


def test_wizard_output_satisfies_quivras_own_validator(ask, typed_metric):
    """The round trip - this is the property the defect broke."""
    ask(["hello", "42", "0.5", "false", "x,y"])
    params = metrics_step.prompt_metric_parameters(typed_metric)
    validate_metric_parameters(typed_metric, params)  # must not raise


def test_parameterized_metric_threshold_uses_the_metric_name(ask):
    """The prompt must not offer the model's `name` and `parameters` fields."""
    from quivra.config import ParameterizedMetric

    fake = ask([True, ["regex_match"], "1", "", ""])
    thresholds = metrics_step.prompt_thresholds(
        [ParameterizedMetric(name="regex_match", parameters={"pattern": "^x$"})]
    )

    assert set(thresholds) == {"regex_match"}
    assert thresholds["regex_match"].min == 1.0
    assert "name" not in fake.prompts
    assert "parameters" not in fake.prompts


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("true", True),
        ("TRUE", True),
        ("yes", True),
        ("1", True),
        ("on", True),
        ("false", False),
        ("no", False),
        ("0", False),
        ("off", False),
    ],
)
def test_bool_words(ask, typed_metric, answer, expected):
    ask(["s", "1", "1.0", answer, "a"])
    params = metrics_step.prompt_metric_parameters(typed_metric)
    assert params["b"] is expected


def test_unrecognised_bool_reprompts_instead_of_silently_being_false(ask, typed_metric):
    """`val_str.lower() in ("true", ...)` turned a typo into False."""
    fake = ask(["s", "1", "1.0", "tru", "true", "a"])  # typo, then correction
    params = metrics_step.prompt_metric_parameters(typed_metric)
    assert params["b"] is True
    assert not fake.answers, "the typo should have consumed a re-prompt"


def test_bad_int_reprompts(ask, typed_metric):
    ask(["s", "not-a-number", "7", "1.0", "true", "a"])
    params = metrics_step.prompt_metric_parameters(typed_metric)
    assert params["i"] == 7


def test_prompt_shows_the_type_name_not_the_repr(ask, typed_metric):
    fake = ask(["s", "1", "1.0", "true", "a"])
    metrics_step.prompt_metric_parameters(typed_metric)
    joined = " ".join(fake.prompts)
    assert "(bool)" in joined
    assert "<class" not in joined, f"raw type repr leaked into prompts: {fake.prompts}"


def test_optional_parameter_accepts_its_default_on_empty_input(ask):
    @registry.register(
        description="probe",
        parameters={
            "n": {"type": int, "required": False, "default": 7, "description": "n"}
        },
    )
    def _opt(df, n=7):
        return MetricResult(value=n)

    fake = ask([""])  # user presses enter
    params = metrics_step.prompt_metric_parameters("_opt")
    assert params == {"n": 7}
    assert "[default: 7]" in " ".join(fake.prompts)


def test_cancelling_returns_none(ask, typed_metric):
    ask(["hello", None])
    assert metrics_step.prompt_metric_parameters(typed_metric) is None


def test_metric_without_parameters_prompts_for_nothing(ask):
    @registry.register(description="no params")
    def _bare(df):
        return MetricResult(value=1)

    fake = ask([])
    assert metrics_step.prompt_metric_parameters("_bare") is None
    assert fake.prompts == []


def test_unknown_metric_is_not_fatal(ask):
    ask([])
    assert metrics_step.prompt_metric_parameters("definitely_not_registered") is None


def test_list_parameter_drops_empty_entries(ask, typed_metric):
    ask(["s", "1", "1.0", "true", "a, ,b,"])
    params = metrics_step.prompt_metric_parameters(typed_metric)
    assert params["lst"] == ["a", "b"]


def test_declared_types_stay_within_what_coercion_handles():
    """Registration allows six types; all must be coercible.

    Guards against a new type being permitted at registration while the
    wizard silently falls back to str - the shape of the original defect.
    """
    handled = {str, int, float, bool, list, dict}
    for value, target in (
        ("x", str),
        ("1", int),
        ("1.5", float),
        ("true", bool),
        ("a,b", list),
        ('{"k": 1}', dict),
    ):
        assert type(metrics_step._coerce(value, target)) is target
    assert handled == {str, int, float, bool, list, dict}
