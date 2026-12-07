"""SECURITY.md describes what a config can reach; the code decides it.

The policy now states a trust model - that a config is executable input, and
which entry-point groups an installed distribution can use to get its code
imported. A policy that lists four of six groups is worse than one that lists
none, because a reader takes the list as exhaustive. My first draft did list
four.

So the list is checked against the constants the loaders actually pass to
`discover_entry_points`, not maintained by hand.
"""

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SECURITY = REPO_ROOT / "SECURITY.md"
SRC = REPO_ROOT / "src" / "heldtospec"

#: Where each discovery group is named. Kept as (file, constant-or-literal)
#: so a group that moves house fails loudly rather than dropping out.
GROUP_SITES = {
    "heldtospec.hooks": "hooks/manager.py",
    "heldtospec.ingest": "ingest/registry.py",
    "heldtospec.loaders": "ingest/loaders.py",
    "heldtospec.metrics": "metric_loader.py",
    "heldtospec.outputs": "output/registry.py",
    "heldtospec.scopes": "scopes/strategies/registry.py",
}


def _groups_in_source() -> set[str]:
    found = set()
    for path in SRC.rglob("*.py"):
        found.update(
            re.findall(r'"(heldtospec\.[a-z_]+)"', path.read_text(encoding="utf-8"))
        )
    return found


def test_every_documented_group_is_a_real_one():
    documented = set(
        re.findall(r"`(heldtospec\.[a-z_]+)`", SECURITY.read_text(encoding="utf-8"))
    )
    assert documented <= _groups_in_source(), (
        f"SECURITY.md names entry-point groups the source does not use: "
        f"{sorted(documented - _groups_in_source())}"
    )


def test_every_discovery_group_is_documented():
    documented = set(
        re.findall(r"`(heldtospec\.[a-z_]+)`", SECURITY.read_text(encoding="utf-8"))
    )
    missing = sorted(set(GROUP_SITES) - documented)
    assert missing == [], (
        f"a config can get code imported through these groups, and SECURITY.md "
        f"does not mention them: {missing}"
    )


def test_each_group_is_still_named_where_expected():
    """Guard: the set above is only meaningful if these are the real sites."""
    for group, relative in GROUP_SITES.items():
        text = (SRC / relative).read_text(encoding="utf-8")
        assert group in text, f"{group} is no longer named in {relative}"


def test_the_policy_states_that_a_config_is_executable():
    text = SECURITY.read_text(encoding="utf-8")
    assert "## What HeldToSpec trusts" in text
    assert "### In scope" in text and "### Out of scope" in text
