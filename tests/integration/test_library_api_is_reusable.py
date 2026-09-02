"""`heldtospec.validate()` is called repeatedly and from threads; the CLI is not.

Every CLI run is a fresh process, so nothing exercises what happens when the
same interpreter validates twice. The library is the other half of a published
package's contract, and the metric registry it relies on is global state.

Nothing covered this. These tests pin the three properties a caller embedding
HeldToSpec in a service depends on:

  * repeated calls return the same answer
  * a call for one config does not disturb a later call for another
  * concurrent calls neither raise nor corrupt each other's results

All three hold today. `duration_ms` is excluded throughout, because timing is
the one column that must vary between runs -- comparing it made an early
version of this check report drift that was not there.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest

import heldtospec

CONFIG = "examples/ex_basic.yaml"
OTHER = "examples/ex_expr_checks.yaml"


def _signature(result):
    """Everything about a result except how long it took."""
    frame = result.results.drop("duration_ms")
    assert frame.height, "no metric rows, so comparing signatures proves nothing"
    return sorted(map(repr, frame.rows()))


def test_repeated_calls_return_the_same_answer():
    first, second, third = (heldtospec.validate(CONFIG) for _ in range(3))

    assert _signature(first) == _signature(second) == _signature(third)
    assert first.exit_code == second.exit_code == third.exit_code == 0


def test_a_different_config_in_between_changes_nothing():
    """Guard against state carried between calls through the global registry."""
    before = heldtospec.validate(CONFIG)
    other = heldtospec.validate(OTHER)
    after = heldtospec.validate(CONFIG)

    assert _signature(before) == _signature(after)
    # And the interleaved config really was different, or this proves nothing.
    assert _signature(other) != _signature(before)


def test_concurrent_calls_do_not_corrupt_each_other():
    baseline = _signature(heldtospec.validate(CONFIG))
    configs = [CONFIG, OTHER] * 4

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(heldtospec.validate, configs))

    same_config = [
        _signature(r) for c, r in zip(configs, results, strict=True) if c == CONFIG
    ]
    assert len(same_config) == 4
    assert all(signature == baseline for signature in same_config)


def test_duration_is_the_only_column_that_drifts():
    """Names the exclusion above, so a new varying column is not hidden by it."""
    first = heldtospec.validate(CONFIG).results
    second = heldtospec.validate(CONFIG).results

    drifting = [
        column
        for column in first.columns
        if first[column].to_list() != second[column].to_list()
    ]
    assert drifting == ["duration_ms"], drifting


@pytest.mark.parametrize("name", sorted(heldtospec.__all__))
def test_every_exported_name_resolves(name):
    """`__all__` is the published contract; a name in it must exist."""
    assert hasattr(heldtospec, name)
