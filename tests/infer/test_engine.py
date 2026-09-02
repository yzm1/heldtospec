import polars as pl
import pytest

from heldtospec.infer.engine import SchemaInferer
from heldtospec.infer.strategy import InferenceStrategy
from heldtospec.infer.types import InferredSchema


@pytest.fixture
def sample_df():
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "name": ["Alice", "Bob", None, "David", "Eve"],
            "age": [25, 30, 35, None, 40],
            "is_active": [True, False, True, True, False],
            "category": ["A", "B", "A", "A", "B"],
            "score": [85.5, 90.0, 88.5, 92.0, 89.5],
        }
    )


def test_inference_strict(sample_df):
    inferer = SchemaInferer(strategy=InferenceStrategy.STRICT)
    schema = inferer.infer(sample_df)

    assert isinstance(schema, InferredSchema)
    assert len(schema.columns) == 6
    assert schema.row_sample_size == 5

    # Check ID column (Integer, Unique, Not Null)
    id_col = next(c for c in schema.columns if c.name == "id")
    assert id_col.inferred_type == "integer"
    assert id_col.nullable is False
    assert id_col.unique_percentage == 1.0
    assert id_col.min_value == 1
    assert id_col.max_value == 5

    # Check Name column (String, Nullable)
    name_col = next(c for c in schema.columns if c.name == "name")
    assert name_col.inferred_type == "string"
    assert name_col.nullable is True
    assert name_col.null_percentage == 0.2

    # Check Category (Enum detection)
    cat_col = next(c for c in schema.columns if c.name == "category")
    assert cat_col.allowed_values == ["A", "B"]


def test_inference_relaxed(sample_df):
    inferer = SchemaInferer(strategy=InferenceStrategy.RELAXED)
    schema = inferer.infer(sample_df)

    # ID should be nullable in RELAXED mode even if no nulls seen?
    # My implementation:
    # if self.strategy == InferenceStrategy.RELAXED and not nullable:
    #     nullable = True

    id_col = next(c for c in schema.columns if c.name == "id")
    assert id_col.nullable is True


def test_empty_df():
    df = pl.DataFrame({"a": [], "b": []}, schema={"a": pl.Int64, "b": pl.Utf8})
    inferer = SchemaInferer()
    schema = inferer.infer(df)

    assert len(schema.columns) == 2
    assert schema.row_sample_size == 0

    a_col = next(c for c in schema.columns if c.name == "a")
    assert a_col.null_percentage == 0.0
    assert a_col.unique_percentage == 0.0
    assert a_col.min_value is None


# --- Added by the infer/generator.py audit ----------------------------------
#
# `heldtospec infer` emitted every threshold as a metric *parameter*, so the config
# it generated was rejected by heldtospec's own validator:
#
#     Metric 'schema_match' does not accept parameters, but got: ['expected_schema']
#     Metric 'column_null_percentage' does not accept parameters, but got: ['max']
#     Metric 'column_uniqueness_percentage' does not accept parameters, but got: ['column', 'min']
#
# Two separate defects were tangled together there. The generator really did
# put thresholds and a bogus `column` where parameters go - but the validator
# was also wrong about `schema_match` and `allowed_values`, which take
# arguments their @register call does not declare.


def _generated_config(
    tmp_path,
    rows="id,status,amount\n1,active,10\n2,closed,20\n3,active,30\n",
    strictness="moderate",
):
    import polars as pl

    from heldtospec.infer import SchemaInferer, generate_config

    data = tmp_path / "data.csv"
    data.write_text(rows, encoding="utf-8")
    schema = SchemaInferer().infer(pl.read_csv(data))
    config = generate_config(schema, source_name="main", strictness=strictness)
    config["sources"][0]["files"][0]["path"] = str(data)
    return config


def _write(tmp_path, config):
    import yaml

    path = tmp_path / "gen.yaml"
    path.write_text(yaml.dump(config, sort_keys=False), encoding="utf-8")
    return path


class TestTheGeneratedConfigIsAccepted:
    def test_it_passes_heldtospecs_own_validator(self, tmp_path):
        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.validator import validate_config

        discover_and_load_all_metrics()
        path = _write(tmp_path, _generated_config(tmp_path))
        result = validate_config(load_configs_from_paths([path]))
        errors = [i.message for i in result.errors if i.severity == "error"]
        assert not errors, errors

    @pytest.mark.parametrize("strictness", ["strict", "moderate", "relaxed"])
    def test_it_passes_against_the_data_it_was_inferred_from(
        self, tmp_path, strictness
    ):
        """The round trip: infer -> run. It used to fail its own output."""
        import heldtospec

        path = _write(tmp_path, _generated_config(tmp_path, strictness=strictness))
        assert heldtospec.validate(path).exit_code == 0


class TestThresholdsAreNotEmittedAsParameters:
    def test_a_metric_that_takes_no_parameters_is_given_none(self, tmp_path):
        """`min`/`max` are not universally thresholds - `range_check` really
        does take them as parameters, and my first version of this test wrongly
        flagged that. The rule that matters is per metric: one that accepts
        nothing must be given nothing."""
        config = _generated_config(tmp_path)
        takes_nothing = {"column_null_percentage", "column_uniqueness_percentage"}
        for task in config["validate"]:
            specs = list(task.get("checks", []))
            for rule in task.get("column_metrics", []):
                specs.extend(rule["metrics"])
            for spec in specs:
                name = spec if isinstance(spec, str) else spec["name"]
                if name in takes_nothing:
                    params = {} if isinstance(spec, str) else spec.get("parameters", {})
                    assert not params, f"{name} was given parameters {list(params)}"

    def test_the_thresholds_land_in_the_thresholds_block(self, tmp_path):
        config = _generated_config(tmp_path)
        completeness = next(
            t for t in config["validate"] if t["name"] == "check_completeness"
        )
        assert completeness["thresholds"]["column_null_percentage"]["max"] == 1.0

    def test_every_emitted_parameter_is_accepted_by_its_metric(self, tmp_path):
        """generate/planner.py had eight metric names that did not exist; this
        checks the parameter names the same way."""
        import inspect

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        registry = get_all_metrics()
        config = _generated_config(tmp_path)
        for task in config["validate"]:
            specs = list(task.get("checks", []))
            for rule in task.get("column_metrics", []):
                specs.extend(rule["metrics"])
            for spec in specs:
                name = spec if isinstance(spec, str) else spec["name"]
                assert name in registry, f"generated an unknown metric '{name}'"
                params = {} if isinstance(spec, str) else spec.get("parameters", {})
                accepted = set(
                    inspect.signature(inspect.unwrap(registry[name])).parameters
                )
                unknown = set(params) - accepted
                assert not unknown, f"{name} does not accept {sorted(unknown)}"


class TestTheValidatorFallsBackToTheSignature:
    """`@register(parameters=...)` is optional, and several metrics take
    arguments without declaring them. Treating an absent declaration as
    "accepts nothing" rejected configs that run perfectly."""

    def test_an_undeclared_but_real_parameter_is_accepted(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.validator import validate_metric_parameters

        discover_and_load_all_metrics()
        validate_metric_parameters("allowed_values", {"values": ["a"]})
        validate_metric_parameters(
            "schema_match", {"expected_schema": {"a": "integer"}}
        )

    def test_a_genuinely_unknown_parameter_is_still_rejected(self):
        from heldtospec.errors import ConfigError
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.validator import validate_metric_parameters

        discover_and_load_all_metrics()
        with pytest.raises(ConfigError, match="unknown parameters"):
            validate_metric_parameters(
                "allowed_values", {"column": "x", "values": ["a"]}
            )

    def test_a_metric_taking_nothing_still_rejects_parameters(self):
        from heldtospec.errors import ConfigError
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.validator import validate_metric_parameters

        discover_and_load_all_metrics()
        # A metric that takes nothing keeps the plainer wording.
        with pytest.raises(ConfigError, match="does not accept parameters"):
            validate_metric_parameters("column_null_percentage", {"max": 1.0})


# --- Added by the infer/patterns.py + ranges.py audit ------------------------
#
# `detect_common_pattern` recognises emails, UUIDs and ISO dates, and
# `analyze_string_length` measures lengths. `engine.py` stores both on the
# profile - and no generator read either:
#
#     $ grep -rn "pattern_regex" src/heldtospec/
#       infer/engine.py:94:  pattern_regex=pattern,
#       infer/types.py:20:   pattern_regex: str | None = None
#
# So `heldtospec infer` recognised a column of email addresses and then generated a
# config that did not check it, while `regex_match` and `string_length_range`
# existed all along.


class TestDetectedPatternsReachTheConfig:
    def test_an_email_column_gets_a_regex_check(self, tmp_path):
        config = _generated_config(tmp_path, rows="email\na@x.com\nb@y.org\nc@z.net\n")
        names = [t["name"] for t in config["validate"]]
        assert "email_pattern" in names

    def test_the_pattern_matches_the_data_it_came_from(self, tmp_path):
        import heldtospec

        path = _write(
            tmp_path,
            _generated_config(tmp_path, rows="email\na@x.com\nb@y.org\nc@z.net\n"),
        )
        assert heldtospec.validate(path).exit_code == 0

    def test_the_check_fails_on_a_non_matching_value(self, tmp_path):
        """A check that cannot fail is not a check."""
        import heldtospec

        config = _generated_config(tmp_path, rows="email\na@x.com\nb@y.org\nc@z.net\n")
        path = _write(tmp_path, config)
        (tmp_path / "data.csv").write_text(
            "email\nNOT-AN-EMAIL\nb@y.org\nc@z.net\n", encoding="utf-8"
        )
        assert heldtospec.validate(path).exit_code != 0

    def test_the_regex_threshold_is_a_percentage(self):
        """regex_match returns % matching; string_length_range returns a COUNT
        outside. The two read alike and behave oppositely."""
        import inspect

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        registry = get_all_metrics()
        assert (
            "percentage"
            in (inspect.unwrap(registry["regex_match"]).__doc__ or "").lower()
        )
        assert (
            "count"
            in (inspect.unwrap(registry["string_length_range"]).__doc__ or "").lower()
        )


class TestStringLengthsReachTheConfig:
    def test_a_string_column_gets_a_length_check(self, tmp_path):
        config = _generated_config(
            tmp_path, rows="code\nAB12\nCD34\nEF56\n", strictness="strict"
        )
        names = [t["name"] for t in config["validate"]]
        assert "code_length" in names

    def test_it_passes_against_its_own_data(self, tmp_path):
        import heldtospec

        path = _write(
            tmp_path,
            _generated_config(
                tmp_path, rows="code\nAB12\nCD34\nEF56\n", strictness="strict"
            ),
        )
        assert heldtospec.validate(path).exit_code == 0

    def test_it_fails_on_an_over_long_value(self, tmp_path):
        import heldtospec

        config = _generated_config(
            tmp_path, rows="code\nAB12\nCD34\nEF56\n", strictness="strict"
        )
        path = _write(tmp_path, config)
        (tmp_path / "data.csv").write_text(
            "code\nAB12\nCD34\nWAY-TOO-LONG\n", encoding="utf-8"
        )
        assert heldtospec.validate(path).exit_code != 0
