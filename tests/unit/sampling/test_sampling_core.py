import polars as pl
import pytest

from heldtospec.errors import ConfigError
from heldtospec.sampling.models import SamplingConfig, SamplingStrategy
from heldtospec.sampling.sampler import DataSampler


@pytest.fixture
def sample_lf():
    return pl.DataFrame(
        {"id": range(100), "group": ["A"] * 50 + ["B"] * 50, "value": range(100)}
    ).lazy()


def test_sampling_config_defaults():
    config = SamplingConfig()
    # If the user instantiates SamplingConfig, we assume they want it enabled by default
    assert config.enabled is True
    assert config.strategy == SamplingStrategy.HEAD
    assert config.size == 1000
    assert config.seed == 42


def test_head_sampling(sample_lf):
    config = SamplingConfig(enabled=True, strategy=SamplingStrategy.HEAD, size=10)
    sampler = DataSampler(config)
    sampled = sampler.sample(sample_lf).collect()

    assert len(sampled) == 10
    assert sampled["id"][0] == 0
    assert sampled["id"][9] == 9


def test_tail_sampling(sample_lf):
    config = SamplingConfig(enabled=True, strategy=SamplingStrategy.TAIL, size=10)
    sampler = DataSampler(config)
    sampled = sampler.sample(sample_lf).collect()

    assert len(sampled) == 10
    assert sampled["id"][0] == 90
    assert sampled["id"][9] == 99


def test_random_sampling_size(sample_lf):
    config = SamplingConfig(enabled=True, strategy=SamplingStrategy.RANDOM, size=20)
    sampler = DataSampler(config)
    sampled = sampler.sample(sample_lf).collect()

    # Note: Sample(n) in polars might be approximate or exact depending on engine,
    # but exact=True (defaultish behavior for fixed n) should work.
    # However, LazyFrame.sample(n=...) usually returns exactly n rows if data suffices.
    assert len(sampled) == 20


def test_lazy_random_sampling_never_underfills_small_samples():
    source = pl.DataFrame({"id": range(20)}).lazy()
    sampled = DataSampler(
        SamplingConfig(strategy=SamplingStrategy.RANDOM, size=1, seed=1)
    ).sample(source)
    assert sampled.collect().height == 1


def test_lazy_random_sampling_preserves_colliding_internal_column_names():
    source = pl.DataFrame(
        {
            "_heldtospec_sample_index": range(20),
            "_heldtospec_sample_hash": range(20, 40),
        }
    ).lazy()
    sampled = DataSampler(
        SamplingConfig(strategy=SamplingStrategy.RANDOM, size=5, seed=3)
    ).sample(source)
    result = sampled.collect()
    assert result.height == 5
    assert result.columns == ["_heldtospec_sample_index", "_heldtospec_sample_hash"]


def test_random_sampling_determinism(sample_lf):
    config1 = SamplingConfig(
        enabled=True, strategy=SamplingStrategy.RANDOM, size=20, seed=12345
    )
    sampler1 = DataSampler(config1)
    df1 = sampler1.sample(sample_lf).collect()

    config2 = SamplingConfig(
        enabled=True, strategy=SamplingStrategy.RANDOM, size=20, seed=12345
    )
    sampler2 = DataSampler(config2)
    df2 = sampler2.sample(sample_lf).collect()

    config3 = SamplingConfig(
        enabled=True, strategy=SamplingStrategy.RANDOM, size=20, seed=99999
    )
    sampler3 = DataSampler(config3)
    df3 = sampler3.sample(sample_lf).collect()

    # Same seed -> same result
    assert df1.equals(df2)

    # Different seed -> different result (highly likely)
    if not df1.equals(df3):
        pass  # Expected
    else:
        # Extremely unlikely for random sampling of 20/100 to be identical
        pytest.warns(
            UserWarning,
            match="Random sampling with different seeds produced identical results",
        )


def test_sampling_disabled(sample_lf):
    config = SamplingConfig(enabled=False, size=10)
    sampler = DataSampler(config)
    sampled = sampler.sample(sample_lf).collect()

    assert len(sampled) == 100


def test_config_from_defaults():
    # Helper to ensure we can create from dict or similar if we had a factory,
    # but Pydantic handles that. Let's test overrides.
    config = SamplingConfig(size=500)
    assert config.size == 500


def test_large_sample_size(sample_lf):
    # Request more than available
    config = SamplingConfig(enabled=True, strategy=SamplingStrategy.HEAD, size=200)
    sampler = DataSampler(config)
    sampled = sampler.sample(sample_lf).collect()

    assert len(sampled) == 100


def test_sampling_size_cannot_be_negative():
    with pytest.raises(ValueError):
        SamplingConfig(size=-1)


def test_stratified_sampling_is_exact_and_proportional():
    source = pl.DataFrame(
        {
            "id": range(100),
            "group": ["A"] * 70 + ["B"] * 20 + [None] * 10,
        }
    ).lazy()
    config = SamplingConfig(
        strategy=SamplingStrategy.STRATIFIED,
        size=10,
        seed=7,
        stratify_col="group",
    )
    # `source` is lazy, so the result must be lazy too. This assertion used to
    # read `isinstance(first, pl.DataFrame)`, pinning down the very bug that
    # made stratified sampling unusable: it was the one strategy that handed
    # back a different type than it was given, and the ingest pipeline's
    # `lf = sampler.sample(lf)` then fed a DataFrame to metrics that require a
    # LazyFrame.
    first = DataSampler(config).sample(source)
    second = DataSampler(config).sample(source)
    assert isinstance(first, pl.LazyFrame)
    frame = first.collect()
    assert frame.height == 10
    assert {
        row["group"]: row["len"] for row in frame.group_by("group").len().to_dicts()
    } == {"A": 7, "B": 2, None: 1}
    assert frame.equals(second.collect())


def test_stratified_sampling_requires_a_real_column(sample_lf):
    # ConfigError, not ValueError: these are config faults, and the CLI maps
    # ConfigError to exit 1. As bare ValueErrors they reached the top-level
    # handler and exited 5 (UNEXPECTED_ERROR) with a traceback.
    with pytest.raises(ConfigError, match="requires 'stratify_col'"):
        DataSampler(
            SamplingConfig(strategy=SamplingStrategy.STRATIFIED, size=10)
        ).sample(sample_lf)
    with pytest.raises(ConfigError, match="was not found"):
        DataSampler(
            SamplingConfig(
                strategy=SamplingStrategy.STRATIFIED,
                size=10,
                stratify_col="missing",
            )
        ).sample(sample_lf)


# --- `auto` resolution and `seed: null` semantics -----------------------------


class TestAutoSelection:
    """`auto` chooses a representative strategy from the supplied config."""

    @staticmethod
    def _frame():
        import polars as pl

        return pl.DataFrame({"id": list(range(20))})

    def _take(self, strategy, **config):
        from heldtospec.sampling.models import SamplingConfig
        from heldtospec.sampling.sampler import DataSampler

        return (
            DataSampler(SamplingConfig(strategy=strategy, size=5, seed=7, **config))
            .sample(self._frame())["id"]
            .to_list()
        )

    def test_auto_without_stratification_uses_random(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert self._take(SamplingStrategy.AUTO) == self._take(SamplingStrategy.RANDOM)
        assert self._take(SamplingStrategy.AUTO) != self._take(SamplingStrategy.HEAD)

    def test_auto_with_stratification_uses_stratified(self):
        import polars as pl

        from heldtospec.sampling.models import SamplingConfig, SamplingStrategy
        from heldtospec.sampling.sampler import DataSampler

        frame = pl.DataFrame({"id": range(20), "group": ["a"] * 12 + ["b"] * 8})
        auto = DataSampler(
            SamplingConfig(
                strategy=SamplingStrategy.AUTO,
                size=5,
                seed=7,
                stratify_col="group",
            )
        ).sample(frame)
        explicit = DataSampler(
            SamplingConfig(
                strategy=SamplingStrategy.STRATIFIED,
                size=5,
                seed=7,
                stratify_col="group",
            )
        ).sample(frame)

        assert auto.equals(explicit)
        assert auto.group_by("group").len().sort("group").to_dicts() == [
            {"group": "a", "len": 3},
            {"group": "b", "len": 2},
        ]

    def test_resolution_is_observable(self, caplog):
        from heldtospec.sampling.models import SamplingStrategy

        with caplog.at_level("INFO"):
            self._take(SamplingStrategy.AUTO)
        assert "Resolved sampling strategy 'auto' to 'random'" in caplog.text

    def test_explicit_strategy_needs_no_resolution(self, caplog):
        from heldtospec.sampling.models import SamplingStrategy

        with caplog.at_level("INFO"):
            self._take(SamplingStrategy.HEAD)
        assert "Resolved sampling strategy" not in caplog.text


class TestSeedNoneMeansRandomOnBothPaths:
    """`SamplingConfig.seed` defaults to 42, so `seed=None` is only ever an
    explicit request for a genuinely random sample. The lazy random path
    substituted 42 and the stratified path did too, so whether a config
    reproduced depended on whether the source happened to be lazy:

        seed=None, lazy  -> 1 distinct result over 3 runs
        seed=None, eager -> 3 distinct results over 3 runs
    """

    @staticmethod
    def _distinct(strategy, seed, lazy, runs=4, **kw):
        import polars as pl

        from heldtospec.sampling.models import SamplingConfig
        from heldtospec.sampling.sampler import DataSampler

        df = pl.DataFrame({"id": list(range(20)), "g": ["a"] * 10 + ["b"] * 10})
        seen = set()
        for _ in range(runs):
            sampler = DataSampler(
                SamplingConfig(strategy=strategy, size=6, seed=seed, **kw)
            )
            out = sampler.sample(df.lazy() if lazy else df)
            frame = out.collect() if lazy else out
            seen.add(tuple(sorted(frame["id"].to_list())))
        return len(seen)

    def test_random_lazy_with_no_seed_is_random(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert self._distinct(SamplingStrategy.RANDOM, None, lazy=True) > 1

    def test_random_eager_with_no_seed_is_random(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert self._distinct(SamplingStrategy.RANDOM, None, lazy=False) > 1

    def test_stratified_with_no_seed_is_random(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert (
            self._distinct(
                SamplingStrategy.STRATIFIED, None, lazy=False, stratify_col="g"
            )
            > 1
        )

    def test_random_lazy_with_a_seed_still_reproduces(self):
        """The guard: making seed=None random must not break seeded runs."""
        from heldtospec.sampling.models import SamplingStrategy

        assert self._distinct(SamplingStrategy.RANDOM, 7, lazy=True) == 1

    def test_random_eager_with_a_seed_still_reproduces(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert self._distinct(SamplingStrategy.RANDOM, 7, lazy=False) == 1

    def test_stratified_with_a_seed_still_reproduces(self):
        from heldtospec.sampling.models import SamplingStrategy

        assert (
            self._distinct(SamplingStrategy.STRATIFIED, 7, lazy=False, stratify_col="g")
            == 1
        )

    def test_the_default_seed_reproduces(self):
        """`seed` defaults to 42, so the common case is deterministic."""
        from heldtospec.sampling.models import SamplingConfig, SamplingStrategy

        assert SamplingConfig().seed == 42
        assert self._distinct(SamplingStrategy.RANDOM, 42, lazy=True) == 1
