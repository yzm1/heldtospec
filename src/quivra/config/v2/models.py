from ..models import (
    AnalysisTask as CheckDefinition,  # Rough mapping?
)
from ..models import (
    MetricSpec,
    ParameterizedMetric,
)
from ..models import (
    ThresholdRule as Condition,  # naming difference
)

# If exact classes were needed by contracts, I might need to reproduce them or refactor mapper.py.
# Contracts seem to define 'CheckDefinition', 'Condition'.
# Let's inspect contracts/mapper.py usage to see what fields it expects.
