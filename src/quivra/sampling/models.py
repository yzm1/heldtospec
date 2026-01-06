from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class SamplingStrategy(str, Enum):
    HEAD = "head"
    TAIL = "tail"
    RANDOM = "random"
    STRATIFIED = "stratified"
    AUTO = "auto"


class SamplingConfig(BaseModel):
    strategy: SamplingStrategy = Field(
        default=SamplingStrategy.HEAD, description="Method to use for sampling"
    )
    size: int = Field(default=1000, description="Target sample size (number of rows)")
    seed: int | None = Field(
        default=42, description="Random seed for deterministic sampling"
    )
    stratify_col: str | None = Field(
        default=None,
        description="Column to stratify on (required for STRATIFIED strategy)",
    )
    enabled: bool = Field(default=True, description="Whether sampling is active")

    model_config = ConfigDict(extra="forbid")
