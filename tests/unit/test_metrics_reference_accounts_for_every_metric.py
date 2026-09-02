"""Every registered metric must be findable from `docs/METRICS.md`.

The page opened with "a comprehensive reference for all built-in metrics",
and three registered metrics were absent from it: `linreg_r2` from
`heldtospec-ml`, and two reasoning checks from `heldtospec-llm`. They are documented
-- in each package's README and in `FEATURES.md` -- so nothing was undocumented.
What was wrong is that a reader looking for `linreg_r2`, in a page claiming to
be comprehensive, would conclude it does not exist.

The split is reasonable: core metrics here, package metrics with their
package. This test holds the *accounting* rather than the split. A metric may
be documented in the reference itself, or named in the table of what each
package contributes. What it may not be is missing from both.
"""

import pathlib

import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

METRICS_DOC = pathlib.Path(__file__).parents[2] / "docs" / "METRICS.md"


#: The registry is process-global and tests register into it -- one in
#: `test_execution_runner.py` leaves `demo_scaled_count_for_test` behind. This
#: sweep must judge what HeldToSpec *ships*, so subjects are filtered by where
#: their callable was defined rather than by whatever happens to be registered
#: when this file runs. Without it the result depends on test order, which is
#: how it first failed: green alone, red in the full suite.
SHIPPED_ROOTS = ("heldtospec", "heldtospec_ml", "heldtospec_llm")


def _shipped_metrics() -> dict[str, object]:
    discover_and_load_all_metrics()
    shipped = {}
    for name, meta in _REGISTRY.items():
        target = meta.callable
        module = getattr(target, "__module__", None) or type(target).__module__
        if module.split(".")[0] in SHIPPED_ROOTS:
            shipped[name] = meta
    return shipped


@pytest.fixture(scope="module")
def documented() -> str:
    discover_and_load_all_metrics()
    return METRICS_DOC.read_text(encoding="utf-8")


def test_there_are_metrics_to_check(documented):
    """Guard: an empty registry would make the sweep below vacuous."""
    assert len(_shipped_metrics()) >= 50


def test_every_shipped_metric_is_named_in_the_reference(documented):
    missing = sorted(name for name in _shipped_metrics() if name not in documented)

    assert not missing, (
        f"registered but absent from docs/METRICS.md: {missing}. Either "
        "document the metric there, or add it to the table of what each "
        "optional package contributes -- a page that claims to be a reference "
        "must account for everything a user can actually run."
    )


def test_the_page_does_not_claim_to_cover_what_it_excludes(documented):
    """It used to say "all built-in metrics" while three were elsewhere."""
    assert "packages/" in documented, (
        "docs/METRICS.md no longer tells the reader that optional packages "
        "register metrics of their own"
    )
