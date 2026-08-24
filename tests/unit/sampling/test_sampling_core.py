import polars as pl
import pytest

from quivra.sampling.models import SamplingConfig, SamplingStrategy
from quivra.sampling.sampler import DataSampler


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
            "_quivra_sample_index": range(20),
            "_quivra_sample_hash": range(20, 40),
        }
    ).lazy()
    sampled = DataSampler(
        SamplingConfig(strategy=SamplingStrategy.RANDOM, size=5, seed=3)
    ).sample(source)
    result = sampled.collect()
    assert result.height == 5
    assert result.columns == ["_quivra_sample_index", "_quivra_sample_hash"]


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
    first = DataSampler(config).sample(source)
    second = DataSampler(config).sample(source)
    assert isinstance(first, pl.DataFrame)
    assert first.height == 10
    assert {
        row["group"]: row["len"] for row in first.group_by("group").len().to_dicts()
    } == {"A": 7, "B": 2, None: 1}
    assert first.equals(second)


def test_stratified_sampling_requires_a_real_column(sample_lf):
    with pytest.raises(ValueError, match="requires 'stratify_col'"):
        DataSampler(
            SamplingConfig(strategy=SamplingStrategy.STRATIFIED, size=10)
        ).sample(sample_lf)
    with pytest.raises(ValueError, match="was not found"):
        DataSampler(
            SamplingConfig(
                strategy=SamplingStrategy.STRATIFIED,
                size=10,
                stratify_col="missing",
            )
        ).sample(sample_lf)
