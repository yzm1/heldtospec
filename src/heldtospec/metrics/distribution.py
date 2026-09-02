"""Re-export shim: these metrics live in `heldtospec.metrics.stats`.

This module used to hold its own copies of all seven metrics below, and the
copies were byte-identical to the ones in `stats.py` - 448 lines duplicated
exactly. Both modules registered the same names, so whichever the loader
imported last won, and `pkgutil.walk_packages` visits them alphabetically:
`stats` beat `distribution`, and every definition in this file was dead.

The registry said nothing, because `@register` logs at DEBUG when a repeat
carries identical metadata and only warns when it differs. Two verbatim copies
are the one case that stays silent - so the duplication was invisible until a
change to one of them made the metadata differ, at which point the warning
finally appeared:

    Re-registering metric 'outlier_count' with DIFFERENT metadata
    (overwriting previous definition).

Worse, before the `metrics/__init__.py` fix (Finding 193) the two entry points
disagreed: `import heldtospec.metrics` ran the old hand-written import list, which
named `distribution` and not `stats`, while `discover_and_load_all_metrics()`
walked the package and reached both. So the two paths gave you different
objects for the same seven metric names.

Kept as a shim rather than deleted, matching `validity_checks.py`, so
`from heldtospec.metrics.distribution import outlier_count` keeps working.
"""

from .stats import (
    ZeroVarianceCheck,
    column_entropy,
    column_kurtosis,
    column_skewness,
    correlation_bounds,
    outlier_count,
    percentile_bounds,
)

__all__ = [
    "ZeroVarianceCheck",
    "column_entropy",
    "column_kurtosis",
    "column_skewness",
    "correlation_bounds",
    "outlier_count",
    "percentile_bounds",
]
