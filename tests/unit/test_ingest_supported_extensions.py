"""What heldtospec says it can read must match what it can read.

There are two loading mechanisms - the loader registry in `ingest/loaders.py`
and the plugins in `ingest/plugins.py` - and only the registry was reported. So
`heldtospec plugins list --loaders` printed 22 extensions and omitted `.json`,
`.yaml` and `.yml`, all three of which load perfectly well::

    .json     -> loaded 3 row(s)
    .yaml     -> loaded 2 row(s)
    f.yml     -> loaded 1 row(s)

A user checking whether heldtospec reads JSON was told it does not.

This is the thirteenth "hardcoded list that drifted from what the code knows"
in the audit, so the tests below check the relationship in both directions
rather than pinning the current answer.
"""

import pytest


def _plugin_extensions() -> set[str]:
    from heldtospec.ingest.registry import registry

    registry.discover_plugins()
    found: set[str] = set()
    for plugin in registry._plugins:
        found.update(getattr(plugin, "extensions", ()) or ())
    return found


class TestTheReportedListMatchesReality:
    def test_every_plugin_extension_is_reported(self):
        from heldtospec.ingest import list_supported_extensions

        reported = set(list_supported_extensions())
        missing = sorted(_plugin_extensions() - reported)
        assert not missing, f"loadable but unreported: {missing}"

    def test_every_registry_extension_is_reported(self):
        from heldtospec.ingest import list_supported_extensions
        from heldtospec.ingest.loaders import _LOADER_REGISTRY

        reported = set(list_supported_extensions())
        missing = sorted(set(_LOADER_REGISTRY) - reported)
        assert not missing, f"registered but unreported: {missing}"

    @pytest.mark.parametrize("extension", [".json", ".yaml", ".yml"])
    def test_the_plugin_only_formats_are_reported(self, extension):
        """These three were the ones actually missing."""
        from heldtospec.ingest import list_supported_extensions

        assert extension in list_supported_extensions()

    def test_the_list_is_sorted_and_free_of_duplicates(self):
        from heldtospec.ingest import list_supported_extensions

        reported = list_supported_extensions()
        assert reported == sorted(set(reported))


class TestReportedExtensionsAreRoutable:
    """A reported extension must reach *some* loader - not necessarily succeed
    on a given file, but never be rejected as an unknown type."""

    def test_no_reported_extension_is_rejected_as_unsupported(self, tmp_path):
        from heldtospec.config.models import FileSource
        from heldtospec.errors import ConfigError
        from heldtospec.ingest import list_supported_extensions, load_source

        unroutable = []
        for extension in list_supported_extensions():
            path = tmp_path / f"probe{extension}"
            path.write_bytes(b"")
            try:
                load_source(FileSource(alias="t", path=str(path)))
            except ConfigError as exc:
                if "Unsupported file type" in str(exc):
                    unroutable.append(extension)
            except Exception:
                # Any other failure means it was routed and the empty file was
                # rejected on its own terms, which is what we want to see.
                pass
        assert not unroutable, f"reported but unroutable: {unroutable}"


class TestTheFormatsActuallyLoad:
    """The end-to-end check the reporting is a proxy for."""

    def _write(self, tmp_path):
        import json

        import polars as pl

        frame = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        files = {}
        frame.write_csv(tmp_path / "f.csv")
        files[".csv"] = tmp_path / "f.csv"
        frame.write_parquet(tmp_path / "f.parquet")
        files[".parquet"] = tmp_path / "f.parquet"
        frame.write_ipc(tmp_path / "f.arrow")
        files[".arrow"] = tmp_path / "f.arrow"
        (tmp_path / "f.tsv").write_text("a\tb\n1\tx\n2\ty\n3\tz\n", encoding="utf-8")
        files[".tsv"] = tmp_path / "f.tsv"
        (tmp_path / "f.json").write_text(json.dumps(frame.to_dicts()), encoding="utf-8")
        files[".json"] = tmp_path / "f.json"
        (tmp_path / "f.jsonl").write_text(
            "\n".join(json.dumps(r) for r in frame.to_dicts()), encoding="utf-8"
        )
        files[".jsonl"] = tmp_path / "f.jsonl"
        (tmp_path / "f.yaml").write_text(
            "- {a: 1, b: x}\n- {a: 2, b: y}\n", encoding="utf-8"
        )
        files[".yaml"] = tmp_path / "f.yaml"
        (tmp_path / "f.yml").write_text("- {a: 1, b: x}\n", encoding="utf-8")
        files[".yml"] = tmp_path / "f.yml"
        (tmp_path / "f.toml").write_text('[[rows]]\na = 1\nb = "x"\n', encoding="utf-8")
        files[".toml"] = tmp_path / "f.toml"
        (tmp_path / "f.xml").write_text(
            "<rows><row><a>1</a><b>x</b></row></rows>", encoding="utf-8"
        )
        files[".xml"] = tmp_path / "f.xml"
        return files

    @pytest.mark.parametrize(
        "extension",
        [
            ".csv",
            ".tsv",
            ".parquet",
            ".arrow",
            ".json",
            ".jsonl",
            ".yaml",
            ".yml",
            ".toml",
            ".xml",
        ],
    )
    def test_a_real_file_of_each_format_loads(self, tmp_path, extension):
        from heldtospec.config.models import FileSource
        from heldtospec.ingest import load_source

        path = self._write(tmp_path)[extension]
        assert load_source(FileSource(alias="t", path=str(path))).collect().height > 0

    def test_an_unknown_extension_is_still_refused(self, tmp_path):
        from heldtospec.config.models import FileSource
        from heldtospec.errors import ConfigError
        from heldtospec.ingest import load_source

        path = tmp_path / "f.bogus"
        path.write_text("nonsense", encoding="utf-8")
        with pytest.raises(ConfigError, match="Unsupported file type"):
            load_source(FileSource(alias="t", path=str(path)))
