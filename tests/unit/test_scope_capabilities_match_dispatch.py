"""A scope's declared capabilities must match the evaluator it dispatches to.

Two independent facts about every bundled scope:

* `EVALUATION_HANDLERS` maps the scope's **name** to the function that will
  actually evaluate it.
* The scope class declares `provides_capabilities`, which is what
  `validate_metric_capabilities` checks a task's metrics against at config time.

Nothing tied them together. Finding 415 was the consequence: the `windowed`
scope dispatched to `_evaluate_iterative_column_metrics` - it genuinely iterates
over columns - but did not declare `ITERATES_OVER_COLUMNS`. Every column metric
used with `scope: windowed` was rejected during config validation for lacking a
capability the run would in fact have provided.

The declaration is the *promise* and the handler is the *behaviour*; a promise
checked only against itself is worth nothing. This derives the expectation from
the handler map and compares it to the declaration, so neither can drift alone -
the mistake findings 413, 417 and 429 were each an instance of.

`tests/unit/test_capability_matching.py` covers `validate_metric_capabilities`
itself, but only with synthetic scopes and metrics defined in the test. It could
not have caught 415, because it never looks at a real scope.
"""

import pytest

from heldtospec.capabilities import ScopeCapability
from heldtospec.evaluator import EVALUATION_HANDLERS
from heldtospec.scopes.strategies import _SCOPE_REGISTRY, get_scope

# What each evaluator requires of the scope feeding it. Keyed by function name
# so that renaming an evaluator without revisiting this fails loudly rather than
# silently dropping the scope from the check.
HANDLER_REQUIRES: dict[str, set[ScopeCapability]] = {
    "_evaluate_iterative_column_metrics": {ScopeCapability.ITERATES_OVER_COLUMNS},
    "_evaluate_slice_aggregate": {
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    },
    "_evaluate_predictor_target": {ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR},
}


def test_every_evaluator_in_the_map_has_a_stated_requirement():
    """Guards the guard: a new evaluator must be given a requirement here, or
    every scope using it drops out of the check below unnoticed."""
    unknown = {
        handler.__name__
        for handler in EVALUATION_HANDLERS.values()
        if handler.__name__ not in HANDLER_REQUIRES
    }
    assert not unknown, (
        f"evaluators with no stated capability requirement: {sorted(unknown)}"
    )


@pytest.mark.parametrize("scope_name", sorted(EVALUATION_HANDLERS))
def test_scope_declares_what_its_evaluator_needs(scope_name):
    handler = EVALUATION_HANDLERS[scope_name]
    required = HANDLER_REQUIRES[handler.__name__]
    declared = set(getattr(get_scope(scope_name), "provides_capabilities", set()) or ())
    assert declared & required, (
        f"scope {scope_name!r} dispatches to {handler.__name__}, which needs one "
        f"of {sorted(c.name for c in required)}, but declares "
        f"{sorted(c.name for c in declared)}. Metrics requiring that capability "
        f"are rejected at config time even though the run would provide it."
    )


def test_the_registry_and_the_handler_map_cover_the_same_scopes():
    """A bundled scope missing from `EVALUATION_HANDLERS` silently falls through
    to the capability-based dispatch meant for third-party scopes; a handler key
    naming no registered scope is dead config that reads as coverage."""
    registered, mapped = set(_SCOPE_REGISTRY), set(EVALUATION_HANDLERS)
    assert registered == mapped, (
        f"registered but unmapped: {sorted(registered - mapped)}; "
        f"mapped but unregistered: {sorted(mapped - registered)}"
    )
