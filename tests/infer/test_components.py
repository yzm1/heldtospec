import polars as pl

from heldtospec.infer.completeness import analyze_completeness
from heldtospec.infer.dtype_mapper import map_polars_dtype
from heldtospec.infer.enums import analyze_categorical
from heldtospec.infer.ranges import analyze_numeric_range


def test_analyze_completeness():
    s = pl.Series([1, None, 3])
    pct, nullable = analyze_completeness(s)
    assert pct == 1 / 3
    assert nullable is True

    s2 = pl.Series([1, 2, 3])
    pct, nullable = analyze_completeness(s2)
    assert pct == 0.0
    assert (
        nullable is False
    )  # But wait, analyze_completeness returns (pct, nullable based on presence)


def test_analyze_numeric_range():
    s = pl.Series([1, 2, 3, 4, 5])
    min_v, max_v, mean, std = analyze_numeric_range(s)
    assert min_v == 1
    assert max_v == 5
    assert mean == 3.0

    s_null = pl.Series([None, None])
    # Polars min/max on all nulls returns None
    min_v, max_v, _, _ = analyze_numeric_range(s_null)
    assert min_v is None


def test_analyze_enums():
    s = pl.Series(["A", "A", "B", "A", "C"])
    allowed = analyze_categorical(s)
    assert sorted(allowed) == ["A", "B", "C"]

    # High cardinality
    s_high = pl.Series([str(i) for i in range(100)])
    allowed = analyze_categorical(s_high)
    assert allowed is None


def test_map_polars_dtype():
    assert map_polars_dtype(pl.Int64) == "integer"
    assert map_polars_dtype(pl.Utf8) == "string"
    assert map_polars_dtype(pl.Categorical) == "categorical"


# --- Added by the infer/ audit ----------------------------------------------
#
# `analyze_categorical` waived its unique-percentage test entirely for samples
# under 100 rows, so a fully-unique primary key looked categorical:
#
#     unique id, 6 rows          -> [1, 2, 3, 4, 5, 6]
#     unique id, 200 rows        -> None
#
# and contracts/generator.py wrote that into a contract as a closed value set,
# capping the table at six rows for the contract's lifetime. It also returned
# None among the allowed values:
#
#     half-null floats, 6 rows   -> [None, 1.0, 3.0, 5.0]
#
# which contradicts the `nullable` / `null_percentage` fields describing the
# same column.


class TestEnumDetection:
    def test_a_unique_key_in_a_small_sample_is_not_an_enum(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        assert analyze_categorical(pl.Series("id", list(range(1, 7)))) is None

    def test_a_unique_key_in_a_large_sample_is_not_an_enum(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        assert analyze_categorical(pl.Series("id", list(range(200)))) is None

    def test_a_genuine_enum_in_a_small_sample_is_still_detected(self):
        """The risk of the fix is losing enums on small samples."""
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        values = analyze_categorical(pl.Series("g", ["a", "a", "a", "b", "b", "b"]))
        assert sorted(values) == ["a", "b"]

    def test_a_genuine_enum_in_a_large_sample_is_still_detected(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        assert sorted(analyze_categorical(pl.Series("g", ["a", "b"] * 100))) == [
            "a",
            "b",
        ]

    def test_mostly_distinct_values_are_not_an_enum(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        assert (
            analyze_categorical(pl.Series("x", ["a", "b", "c", "d", "e", "e"])) is None
        )

    def test_booleans_are_still_an_enum(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        assert sorted(
            analyze_categorical(pl.Series("b", [True, False, True])), key=str
        ) == [
            False,
            True,
        ]

    def test_null_is_never_an_allowed_value(self):
        import polars as pl

        from heldtospec.infer.enums import analyze_categorical

        values = analyze_categorical(pl.Series("g", ["a", "a", None, "b", "b", None]))
        assert values is not None
        assert None not in values


class TestUnimplementedStrategiesAreNotSilent:
    def test_statistical_warns_and_falls_back(self, caplog):
        """Its docstring promises 3-sigma bounds; nothing implements it, and it
        behaved identically to STRICT with nothing said."""
        import polars as pl

        from heldtospec.infer import InferenceStrategy, SchemaInferer

        with caplog.at_level("WARNING"):
            profile = (
                SchemaInferer(strategy=InferenceStrategy.STATISTICAL)
                .infer(pl.DataFrame({"v": [1, 2, 3]}))
                .columns[0]
            )
        assert "not implemented" in caplog.text
        assert profile.nullable is False

    def test_the_implemented_strategies_are_silent(self, caplog):
        import polars as pl

        from heldtospec.infer import InferenceStrategy, SchemaInferer

        with caplog.at_level("WARNING"):
            for strategy in (InferenceStrategy.STRICT, InferenceStrategy.RELAXED):
                SchemaInferer(strategy=strategy).infer(pl.DataFrame({"v": [1, 2, 3]}))
        assert "not implemented" not in caplog.text

    def test_relaxed_still_differs_from_strict(self):
        import polars as pl

        from heldtospec.infer import InferenceStrategy, SchemaInferer

        df = pl.DataFrame({"v": [1, 2, 3]})
        strict = SchemaInferer(strategy=InferenceStrategy.STRICT).infer(df).columns[0]
        relaxed = SchemaInferer(strategy=InferenceStrategy.RELAXED).infer(df).columns[0]
        assert strict.nullable is False
        assert relaxed.nullable is True
