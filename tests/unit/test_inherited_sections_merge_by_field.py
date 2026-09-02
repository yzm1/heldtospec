"""A child overriding one field of a section must not reset the others.

`RootConfig.merge` consults `model_fields_set` so that a config which never
mentions `degradation:` cannot clobber a parent that does -- its own comment
says the point is to stop "a later config's defaults" overwriting "an earlier
explicit value". That check was applied one level up and not inside the
section, so a child mentioning the section at all replaced the whole block:

    parent:  degradation: {continue_on_error: true, max_failures: 5}
    child:   degradation: {max_failures: 99}
    result:  degradation: {continue_on_error: FALSE, max_failures: 99}

Raising one number silently turned degradation mode off, moving the run from
"continue and report partial success" (exit 6) to "stop at the first failure".
Nothing said so; the value simply fell back to its default.

The same rule as before, applied at every depth: only fields the child
actually set are taken.
"""

from __future__ import annotations

import textwrap

import pytest

from heldtospec.cli.config_loader import load_configs_from_paths


@pytest.fixture
def parent(tmp_path):
    (tmp_path / "d.csv").write_text("a\n1\n")
    path = tmp_path / "parent.yaml"
    path.write_text(
        textwrap.dedent("""
        extends: null
        degradation: {continue_on_error: true, max_failures: 5}
        runtime: {health: {enabled: true, port: 9999}}
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """)
    )
    return path


def _child(tmp_path, parent, body: str):
    path = tmp_path / "child.yaml"
    path.write_text(f"extends: {parent.name}\n{body}")
    return load_configs_from_paths([str(path)])


def test_an_unmentioned_field_is_inherited(tmp_path, parent):
    """The defect: overriding max_failures used to reset continue_on_error."""
    config = _child(tmp_path, parent, "degradation: {max_failures: 99}\n")

    assert config.degradation.max_failures == 99
    assert config.degradation.continue_on_error is True, (
        "the parent's explicit setting was replaced by the child's default"
    )


def test_an_explicitly_set_field_still_wins(tmp_path, parent):
    """The fix must not turn an override into an inherit."""
    config = _child(tmp_path, parent, "degradation: {continue_on_error: false}\n")

    assert config.degradation.continue_on_error is False
    assert config.degradation.max_failures == 5, "the untouched field should carry"


def test_a_section_the_child_never_mentions_survives_whole(tmp_path, parent):
    """Already true before, and still true: the top-level guard is unchanged."""
    config = _child(tmp_path, parent, "metric_packages: [anything]\n")

    assert config.degradation.continue_on_error is True
    assert config.degradation.max_failures == 5


def test_nesting_goes_all_the_way_down(tmp_path, parent):
    """`runtime.health` is two levels deep; the rule applies there too."""
    config = _child(tmp_path, parent, "runtime: {health: {port: 7777}}\n")

    assert config.runtime.health.port == 7777
    assert config.runtime.health.enabled is True, (
        "the parent enabled the health server; changing its port must not switch it off"
    )


def test_the_result_still_knows_which_fields_were_set(tmp_path, parent):
    """A third config merging on top must see the same distinction, or the
    rule holds for two files and breaks for three."""
    grandparent = tmp_path / "gp.yaml"
    grandparent.write_text(
        "extends: null\n"
        "degradation: {continue_on_error: true, max_failures: 5}\n"
        "sources: [{name: s, files: [{alias: m, path: d.csv}]}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n"
    )
    middle = tmp_path / "mid.yaml"
    middle.write_text("extends: gp.yaml\ndegradation: {max_failures: 50}\n")
    leaf = tmp_path / "leaf.yaml"
    leaf.write_text("extends: mid.yaml\ndegradation: {max_failure_percentage: 0.5}\n")

    config = load_configs_from_paths([str(leaf)])

    assert config.degradation.continue_on_error is True
    assert config.degradation.max_failures == 50
    assert config.degradation.max_failure_percentage == 0.5
