"""Importing this package registers every built-in metric.

That is what the file always claimed to do - the comment read "Explicitly
import submodules to ensure @register decorators are executed when the
'metrics' package is imported" - above a hand-maintained list that had drifted
to 66 of the 82 metrics that exist. Missing: `correlation`, `stats`,
`table_checks`, `temporal`, and `network/source_validation` (the list *did*
name `network`, but `network/__init__.py` is empty, so importing it reaches
nothing). `discover_and_load_all_metrics` walks the package and so never
noticed; anyone importing the package directly got a registry short by
`timestamp_ordering`, `primary_key_valid`, `pearson_r` and thirteen others,
with nothing said about it.

The list is now discovered rather than written down, which is the same fix the
loader-registry and supported-extensions findings got. Per-module import
errors are logged and skipped, matching `metric_loader`, so one metric module
that needs an absent optional dependency cannot take the whole package with it.
"""

import importlib
import pkgutil

from heldtospec.log import logger

_failed: list[str] = []

for _module in pkgutil.walk_packages(__path__, prefix=__name__ + "."):
    try:
        importlib.import_module(_module.name)
    except Exception as exc:  # noqa: BLE001 - one bad module must not hide the rest
        _failed.append(_module.name)
        logger.warning("Could not import metric module '%s': %s", _module.name, exc)

if _failed:
    logger.warning(
        "Metrics package initialized with %d module(s) skipped.", len(_failed)
    )
else:
    logger.debug("Metrics package initialized; all submodules imported.")
