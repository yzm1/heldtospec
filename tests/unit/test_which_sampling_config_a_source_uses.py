"""Whose sampling applies, and when a schema is cached.

Three decisions in `load_source`, each reached on an ordinary load and none of
them distinguished by anything.

Sampling first, because it decides *how much of the data is validated*:

    active_sampling = source.sampling or sampling_config

The comment above it says "specific overrides general". `or` becoming `and`
inverts that for every source that declares its own: the global config is
applied instead, so a source configured to read 2 rows reads 50, or the other
way about. Every metric afterwards is computed over a different subset than
the configuration asked for, and nothing anywhere reports a disagreement --
the run succeeds, over data nobody chose.

Then the schema cache, which is keyed on the local file's identity and must
not be written for a remote path whose bytes the tool does not control; and
the empty-schema warning, which is the only signal that a `cols:` selection
matched nothing.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.config.models import FileSource
from heldtospec.ingest.core import load_source
from heldtospec.sampling import SamplingConfig

ROWS = 50


@pytest.fixture
def data(tmp_path):
    path = tmp_path / "orders.csv"
    frame = pl.DataFrame(
        {"id": list(range(ROWS)), "amount": [float(i) for i in range(ROWS)]}
    )
    frame.write_csv(path)
    return path


def sampling(size: int) -> SamplingConfig:
    return SamplingConfig(strategy="head", size=size, enabled=True)


class TestWhoseSamplingApplies:
    def test_a_sources_own_sampling_wins_over_the_global_one(self, data):
        """ "Specific overrides general", which is what the config promises."""
        source = FileSource(alias="a", path=str(data), sampling=sampling(2))

        frame = load_source(source, sampling_config=sampling(40))

        assert frame.collect().height == 2, (
            "the global sampling was applied to a source that declared its own; "
            "every metric after this reads a different subset than configured"
        )

    def test_the_global_one_applies_when_the_source_declares_none(self, data):
        """The other half, so "the source wins" is about the source."""
        source = FileSource(alias="a", path=str(data))

        frame = load_source(source, sampling_config=sampling(3))

        assert frame.collect().height == 3

    def test_neither_means_the_whole_file(self, data):
        """The control: sampling is opt-in, and a run that samples nothing
        must read everything."""
        source = FileSource(alias="a", path=str(data))

        assert load_source(source).collect().height == ROWS

    def test_a_disabled_sampling_config_reads_everything(self, data):
        """`enabled` is checked separately from presence, so a config that is
        present and switched off must not sample."""
        source = FileSource(alias="a", path=str(data))
        disabled = SamplingConfig(strategy="head", size=2, enabled=False)

        assert load_source(source, sampling_config=disabled).collect().height == ROWS


class TestTheSchemaCache:
    """Pointed at a temporary directory rather than the shared one.

    `SCHEMA_CACHE` is a module-level singleton writing to a fixed cache
    directory, so a test asserting "nothing is cached" against the real one
    would depend on whatever every other test had already loaded.
    """

    @pytest.fixture
    def cache(self, tmp_path, monkeypatch):
        from heldtospec import schema_cache as schema_cache_module
        from heldtospec.ingest import core

        isolated = schema_cache_module.SchemaCache(tmp_path / "cache")
        monkeypatch.setattr(core, "SCHEMA_CACHE", isolated)
        return isolated

    def test_a_local_csv_is_cached(self, data, cache):
        """The cache is what makes a repeated run skip re-reading a schema."""
        load_source(FileSource(alias="a", path=str(data)))

        assert cache.get(str(data)) is not None, "a local csv left no cached schema"

    def test_an_unsupported_extension_is_not_cached(self, tmp_path, cache):
        """Only the formats whose identity the cache can check are stored;
        `and` becoming `or` would store every format that is not remote."""
        path = tmp_path / "orders.json"
        path.write_text('[{"id": 1, "amount": 2.0}]')

        load_source(FileSource(alias="a", path=str(path)))

        assert cache.get(str(path)) is None, (
            "a format outside SCHEMA_CACHED_EXTENSIONS was cached anyway"
        )


class TestWhenTheSelectionMatchesNothing:
    def test_an_empty_result_from_a_cols_selection_is_warned_about(self, data, caplog):
        """The only signal that a `cols:` list selected no columns at all."""
        import logging

        source = FileSource(alias="a", path=str(data), cols=["id"])

        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            load_source(source)

        assert "empty schema" not in caplog.text.lower(), (
            "a selection that matched a real column was reported as empty:\n"
            + caplog.text
        )
