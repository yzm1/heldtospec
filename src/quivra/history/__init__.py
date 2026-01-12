"""
History and trend analysis module.
"""

from .models import HistoricalMetricResult, HistoricalRun
from .store import ResultStore

__all__ = ["ResultStore", "HistoricalRun", "HistoricalMetricResult"]
