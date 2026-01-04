# src/quivra/contracts/models.py

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class Owner(BaseModel):
    team: str
    slack: str | None = None
    email: str | None = None


class Consumer(BaseModel):
    team: str
    use_case: str | None = None


class ColumnConstraint(BaseModel):
    min: float | None = None
    max: float | None = None
    regex: str | None = None

    model_config = ConfigDict(extra="forbid")


class ColumnDefinition(BaseModel):
    name: str
    type: str  # Polars type string or generic type
    nullable: bool = True
    unique: bool = False
    description: str | None = None
    references: str | None = None  # FK: dataset.column
    allowed_values: list[Any] | None = None
    constraints: ColumnConstraint | list[ColumnConstraint] | None = None


class SchemaDefinition(BaseModel):
    columns: list[ColumnDefinition]


class FreshnessSLA(BaseModel):
    max_age: str
    timestamp_column: str


class CompletenessSLA(BaseModel):
    min_rows: int | None = None
    max_null_percentage: float | None = None


class QualitySLA(BaseModel):
    min_validity: float = 0.99


class SLADefinition(BaseModel):
    freshness: FreshnessSLA | None = None
    completeness: CompletenessSLA | None = None
    quality: QualitySLA | None = None


class ContractCheck(BaseModel):
    name: str
    expr: str | None = None
    metric: str | None = None
    # We might want to reuse CheckDefinition from config.v2 but let's keep it simple for now
    # or import it if we want full power.
    # For now, the plan shows simple checks.


class ContractDefinition(BaseModel):
    name: str
    version: str
    description: str | None = None
    owner: Owner | None = None
    consumers: list[Consumer] = Field(default_factory=list)
    data_schema: SchemaDefinition = Field(alias="schema")
    sla: SLADefinition | None = None
    checks: list[ContractCheck] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class ContractFile(BaseModel):
    contract: ContractDefinition
