# src/heldtospec/contracts/models.py

from typing import Any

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


#: Why a promise is deliberately undefended, keyed by the clause kind it
#: applies to (`references`, `not_null`, `range_max`, ...). This is the one
#: field on the whole artifact axis that has to be written by a person: every
#: other kind -- whether a type is enforced by the store, whether a checker was
#: compiled, whether a test exists -- is observable from the artifacts, and
#: asking for it would be asking the author to restate what the tool can see.
#: Whether a promise is *intentionally* unprotected is not observable from
#: anything, so it is declared, and a clause with no check and no reason stays
#: a finding.
AcceptedReasons = dict[str, str]


class ColumnDefinition(BaseModel):
    name: str
    type: str  # Polars type string or generic type
    nullable: bool = True
    unique: bool = False
    description: str | None = None
    references: str | None = None  # FK: dataset.column
    allowed_values: list[Any] | None = None
    constraints: ColumnConstraint | list[ColumnConstraint] | None = None
    #: Keyed by clause kind, because a column makes several promises at once. A
    #: single column-level flag would accept the foreign key and silently
    #: accept the uniqueness alongside it.
    accepted: AcceptedReasons | None = None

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
    accepted: AcceptedReasons | None = None

    model_config = _STRICT


class ContractCheck(BaseModel):
    name: str
    expr: str | None = None
    metric: str | None = None
    # For now, the plan shows simple checks.
    #: A single string rather than a mapping: a named check is one promise.
    accepted: str | None = None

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


def unresolvable_column_types(contract: ContractDefinition) -> list[tuple[str, str]]:
    """Declared column types that `schema_match` can never match.

    `contract lint` accepted `type: not_a_type` and reported the contract
    valid. `contract verify` then failed it -- with "Data failed contract
    verification", blaming the data for a defect in the contract, and sending
    the wrong person to investigate.

    There is no closed vocabulary to check against: `_normalize_type` resolves
    the aliases it knows and otherwise compares the string as written to the
    lower-cased Polars dtype name, so every Polars type works without being
    listed. What can be checked is whether a declared type resolves to
    *anything* -- an alias or a real dtype. One that resolves to neither
    cannot match any column, whatever the data holds.

    Returns (column name, declared type) for each one that cannot.
    """
    import polars as pl

    from ..metrics.schema_checks import TYPE_ALIASES, _normalize_type

    known = {
        name.lower()
        for name in dir(pl.datatypes)
        if isinstance(getattr(pl.datatypes, name, None), type)
        and issubclass(getattr(pl.datatypes, name), pl.DataType)
    }
    known |= set(TYPE_ALIASES) | set(TYPE_ALIASES.values())

    schema = getattr(contract, "data_schema", None)
    if schema is None:
        return []
    return [
        (column.name, column.type)
        for column in schema.columns
        if _normalize_type(column.type) not in known
    ]
