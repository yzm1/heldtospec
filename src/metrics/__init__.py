# src/metrics/__init__.py

# Explicitly import submodules to ensure @register decorators are executed
# when the 'metrics' package is imported.
from quivra.log import logger  # Import the logger

# Import subpackages if they contain modules with registered metrics
from . import (
    basic_stats as basic_stats,
)

# Import modules containing metrics
# Add imports for other files containing metrics if they exist:
from . import completeness, convergence

# from . import linreg_r2
# from . import pearson_r
from . import (
    consistency_checks as consistency_checks,
)
from . import (
    network as network,
)
from . import (
    schema_checks as schema_checks,
)
from . import (
    stability_checks as stability_checks,
)
from . import (
    stats as stats,
)
from . import (
    string_checks as string_checks,
)
from . import (
    validity_checks as validity_checks,
)

# from . import llm # Uncomment if llm directory has metrics with @register

logger.debug("Metrics package initialized and submodules imported.")
