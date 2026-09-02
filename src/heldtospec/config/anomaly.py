from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AnomalyDetectionConfig(BaseModel):
    """Configuration for anomaly detection within an AnalysisTask."""

    # Every other config model forbids extras; this one did not, so a typo was
    # accepted in silence and detection ran with the defaults:
    #
    #   anomaly_detection:
    #     sensitivty: high      # missing 'i'
    #     algorthm: iqr         # missing 'i'
    #
    # loaded clean and detected at medium/zscore. The user gets weaker checking
    # than they configured and nothing says so.
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    sensitivity: Literal["low", "medium", "high"] = "medium"
    algorithm: Literal["zscore", "iqr", "mad"] = "zscore"
    #: Minimum baseline observations required before a value is judged.
    #: Enforced in `heldtospec.cli.watch.run_detection`.
    min_samples: int = Field(default=10, ge=1)
