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

    enabled: bool = Field(
        default=True,
        description="Evaluate this task's metrics against stored baselines.",
    )
    sensitivity: Literal["low", "medium", "high"] = Field(
        default="medium",
        description="Detection sensitivity; higher values flag smaller deviations.",
    )
    algorithm: Literal["zscore", "iqr", "mad"] = Field(
        default="zscore",
        description="Statistical method used to compare a value with its baseline.",
    )
    #: Minimum baseline observations required before a value is judged.
    #: Enforced in `heldtospec.cli.watch.run_detection`.
    min_samples: int = Field(
        default=10,
        ge=1,
        description="Baseline observations required before judging a value.",
    )
