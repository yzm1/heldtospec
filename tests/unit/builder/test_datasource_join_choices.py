"""Every join type the builder offers must be one the schema accepts.

The builder offered `outer`, which the schema accepted but Polars deprecated
in 0.20.29. Rather than re-check that one name forever, this pins the general
invariant: the wizard must never present a choice that produces a config
heldtospec rejects, in either direction.
"""

import inspect
import re

import pytest

from heldtospec.builder.steps import datasource
from heldtospec.config import JoinRule


def _offered_join_types() -> list[str]:
    """The choices list from the 'Join type:' prompt, read from the source.

    Read rather than executed because reaching that prompt means driving the
    whole file-spec wizard first; the point here is the literal list.
    """
    src = inspect.getsource(datasource.prompt_dataset)
    match = re.search(r'"Join type:",.*?choices=\[(.*?)\]', src, re.S)
    assert match, "could not locate the join-type choices in prompt_dataset"
    return re.findall(r'"([a-z_]+)"', match.group(1))


def test_the_choices_were_actually_found():
    """Guards the regex above - an empty list would make everything pass."""
    offered = _offered_join_types()
    assert len(offered) >= 5, f"suspiciously few choices parsed: {offered}"
    assert "inner" in offered


@pytest.mark.parametrize("how", _offered_join_types())
def test_every_offered_join_type_is_valid_in_config(how):
    rule = JoinRule(left="a.k", right="b.k", how=how)
    assert rule.how == how


def test_the_builder_does_not_offer_the_deprecated_spelling():
    offered = _offered_join_types()
    assert "outer" not in offered, (
        "the builder offers `outer`, which Polars deprecated in 0.20.29; "
        "offer `full` instead (configs may still say `outer`)"
    )
    assert "full" in offered


def test_outer_is_still_accepted_in_hand_written_configs():
    """Dropping it from the wizard must not break configs already using it."""
    assert JoinRule(left="a.k", right="b.k", how="outer").polars_how == "full"
