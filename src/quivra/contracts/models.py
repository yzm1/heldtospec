# src/quivra/contracts/models.py

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

#: A contract is a published promise, so a key nobody recognises is a promise
#: that silently went missing. Only `ColumnConstraint` forbade extras, so::
#:
#:     nullible: false            -> column stayed nullable
#:     uniqe: true                -> column was not unique
#:     max_null_percantage: 0.01  -> no null SLA at all
#:     ownr: {team: x}            -> no owner
#:
#: all loaded clean, and every constraint the author wrote was quietly dropped.
_STRICT = ConfigDict(extra="forbid")


class Owner(BaseModel):
    team: str
    slack: str | None = None
    email: str | None = None

    model_config = _STRICT


class Consumer(BaseModel):
    team: str
    use_case: str | None = None

    model_config = _STRICT


class ColumnConstraint(BaseModel):
    min: float | None = None
    max: float | None = None
    regex: str | None = None

    model_config = _STRICT


class ColumnDefinition(BaseModel):
    name: str
    type: str  # Polars type string or generic type
    nullable: bool = True
    unique: bool = False
    description: str | None = None
    references: str | None = None  # FK: dataset.column
    allowed_values: list[Any] | None = None
    constraints: ColumnConstraint | list[ColumnConstraint] | None = None

    model_config = _STRICT


class SchemaDefinition(BaseModel):
    columns: list[ColumnDefinition]

    model_config = _STRICT


class FreshnessSLA(BaseModel):
    max_age: str
    timestamp_column: str

    model_config = _STRICT


class CompletenessSLA(BaseModel):
    min_rows: int | None = Field(default=None, ge=0)
    #: A fraction, not a percentage. Unbounded, `max_null_percentage: 50` -
    #: the natural way to write "50%" - became a limit of 5000 against a metric
    #: that reports 0-100, so the SLA could never be violated.
    max_null_percentage: float | None = Field(default=None, ge=0.0, le=1.0)

    model_config = _STRICT


class QualitySLA(BaseModel):
    min_validity: float = Field(default=0.99, ge=0.0, le=1.0)

    model_config = _STRICT


class SLADefinition(BaseModel):
    freshness: FreshnessSLA | None = None
    completeness: CompletenessSLA | None = None
    quality: QualitySLA | None = None

    model_config = _STRICT


class ContractCheck(BaseModel):
    name: str
    expr: str | None = None
    metric: str | None = None
    # For now, the plan shows simple checks.

    model_config = _STRICT


class ContractDefinition(BaseModel):
    name: str
    version: str
    description: str | None = None
    owner: Owner | None = None
    consumers: list[Consumer] = Field(default_factory=list)
    data_schema: SchemaDefinition = Field(alias="schema")
    sla: SLADefinition | None = None
    checks: list[ContractCheck] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ContractFile(BaseModel):
    contract: ContractDefinition

    model_config = _STRICT
