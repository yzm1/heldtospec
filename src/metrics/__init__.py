# src/metrics/__init__.py

# Explicitly import submodules to ensure @register decorators are executed
# when the 'metrics' package is imported.
from quivra.log import logger  # Import the logger

# Import modules containing metrics
# Add imports for other files containing metrics if they exist:
# from . import completeness
# from . import convergence
# from . import linreg_r2
# from . import pearson_r
# Import subpackages if they contain modules with registered metrics
from . import (
    basic_stats,
    consistency_checks,
    ml,
    network,
    pearson_r,
    stability_checks,
    validity_checks,
)

# from . import llm # Uncomment if llm directory has metrics with @register

logger.debug("Metrics package initialized and submodules imported.")
