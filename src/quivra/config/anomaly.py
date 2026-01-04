from typing import Literal, Optional

from pydantic import BaseModel


class AnomalyDetectionConfig(BaseModel):
    """Configuration for anomaly detection within an AnalysisTask."""

    enabled: bool = True
    sensitivity: Literal["low", "medium", "high"] = "medium"
    algorithm: Literal["zscore", "iqr", "mad"] = "zscore"
    min_samples: int = 10
