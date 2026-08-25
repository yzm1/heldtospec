"""The examples must keep working, and the duplicated scaffold must stay in step.

Two invariants, both of which were violated when this file was written.

`examples/ex_custom_outputs.yaml` declared `version: 1` while
`CURRENT_CONFIG_VERSION` is 0.2, so loading it logged

    Config version v1.0 is newer than supported v0.2. Proceeding without
    migration (might fail).

Every other example declares "0.2". Examples are the code users copy, so one
that teaches an unsupported version is worse than one that is merely out of
date.

Separately, `examples/plugin-template/` and `src/quivra/cli/templates/plugin/`
are two copies of the same eight-file scaffold and nothing kept them in step -
three of the eight had already diverged. The CLI copy is what
`quivra create-plugin` writes; the `examples/` copy is what people read, linked
from `docs/PLUGIN_API_VERSIONING.md`. Comments that exist only in one of them
(such as the note that `ValidationResult` has no `metrics` dict) are exactly
what stops a reader reintroducing a fixed bug.
"""

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_COPY = REPO_ROOT / "examples" / "plugin-template"
CLI_COPY = REPO_ROOT / "src" / "quivra" / "cli" / "templates" / "plugin"

# README.md is the one file that *must* differ. The CLI copy is scaffolded out
# into a user's new project, where a repo-relative path resolves to nothing, so
# it carries an absolute URL; the examples copy stays in the repo and uses the
# relative path. See the dedicated test below.
INTENTIONALLY_DIFFERENT = {"README.md"}


def _tracked(prefix: str) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", prefix], cwd=REPO_ROOT, capture_output=True, text=True,
        check=True,
    ).stdout.split()
    return sorted(path[len(prefix) :].lstrip("/") for path in out)


def test_the_two_scaffold_copies_hold_the_same_files():
    assert _tracked("examples/plugin-template") == _tracked(
        "src/quivra/cli/templates/plugin"
    )


@pytest.mark.parametrize("relative", _tracked("examples/plugin-template"))
def test_the_two_scaffold_copies_agree(relative):
    if relative in INTENTIONALLY_DIFFERENT:
        pytest.skip("differs on purpose - covered by the README test below")
    example = (EXAMPLE_COPY / relative).read_text(encoding="utf-8")
    packaged = (CLI_COPY / relative).read_text(encoding="utf-8")
    assert example == packaged, (
        f"{relative} has drifted between examples/plugin-template and the "
        "scaffold quivra create-plugin writes"
    )


class TestTheReadmeDifferenceIsTheIntendedOne:
    """Pins *why* the exception exists, so it cannot become cover for drift."""

    def test_the_packaged_copy_uses_an_absolute_url(self):
        """It is copied into a user's project, where a relative path breaks."""
        text = (CLI_COPY / "README.md").read_text(encoding="utf-8")
        assert "https://github.com/" in text
        assert "](../../docs/" not in text

    def test_the_examples_copy_uses_a_relative_path_that_resolves(self):
        text = (EXAMPLE_COPY / "README.md").read_text(encoding="utf-8")
        assert "](../../docs/PLUGIN_API_VERSIONING.md)" in text
        assert (REPO_ROOT / "docs" / "PLUGIN_API_VERSIONING.md").is_file()


def _example_configs() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "examples"], cwd=REPO_ROOT, capture_output=True, text=True,
        check=True,
    ).stdout.split()
    # `data/` holds sample *data* that happens to be YAML, not configs.
    return sorted(
        path
        for path in out
        if path.endswith((".yaml", ".yml")) and "/data/" not in path
    )


@pytest.mark.parametrize("relative", _example_configs())
def test_every_example_config_declares_a_supported_version(relative):
    """A version the tool does not support makes the loader warn "might fail" -
    and examples are what people copy."""
    import yaml

    from quivra.config.versioning import CURRENT_CONFIG_VERSION

    raw = yaml.safe_load((REPO_ROOT / relative).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "version" not in raw:
        pytest.skip("no version key - inherited or fragment config")
    declared = str(raw["version"])
    supported = f"{CURRENT_CONFIG_VERSION.major}.{CURRENT_CONFIG_VERSION.minor}"
    assert declared == supported, (
        f"{relative} declares version {declared!r}; supported is {supported!r}"
    )
