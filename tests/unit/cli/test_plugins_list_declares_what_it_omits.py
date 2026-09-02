"""`plugins list` renders four of the six plugin entry-point groups.

`plugin_contract.PLUGIN_ENTRY_POINT_GROUPS` declares six: metrics, loaders,
outputs, ingest, scopes, hooks. `plugins list` has a section and a filter flag
for four of them, and its no-filter path shows those same four. A user who
installed a `heldtospec.hooks` or `heldtospec.ingest` plugin and ran `plugins list` to
check it had loaded saw nothing, with no way to distinguish that from the
plugin not being installed at all.

`plugins entrypoints` iterates all six and does show them, so the fix here is
to say so rather than to build two more registry-backed sections.
"""

import importlib

from heldtospec.plugin_contract import PLUGIN_ENTRY_POINT_GROUPS

plugins_mod = importlib.import_module("heldtospec.cli.plugins")

#: The groups `plugins list` actually renders.
RENDERED = {
    "heldtospec.metrics",
    "heldtospec.loaders",
    "heldtospec.outputs",
    "heldtospec.scopes",
}

#: The groups it does not, and therefore must point elsewhere for.
OMITTED = {"heldtospec.hooks", "heldtospec.ingest"}


def test_the_split_still_matches_the_declared_groups():
    """Guard: if a group is added or renamed, this test must not quietly pass."""
    assert set(PLUGIN_ENTRY_POINT_GROUPS) == RENDERED | OMITTED
    assert not RENDERED & OMITTED


def test_every_omitted_group_is_named_in_the_output(capsys):
    """The omission has to be visible, not silent."""
    plugins_mod.list_plugins(
        show_metrics=False, show_loaders=False, show_outputs=False, show_scopes=False
    )
    output = capsys.readouterr().out

    for group in sorted(OMITTED):
        assert group in output, f"{group} is omitted but never mentioned: {output!r}"
    assert "entrypoints" in output


def test_entrypoints_still_covers_all_six():
    """The command the note redirects to must actually reach every group.

    Read from the source rather than run, because what is installed in any
    given environment decides what a real run prints.
    """
    source = (
        importlib.resources.files("heldtospec.cli").joinpath("plugins.py").read_text()
        if hasattr(importlib, "resources")
        else ""
    )
    assert "for group in PLUGIN_ENTRY_POINT_GROUPS:" in source
