# src/heldtospec/config.py
"""
Pydantic models defines the configuration schema for HeldToSpec.

This module contains the data models used to parse and validate the
YAML configuration files, including Data Sources, Analysis Tasks,
and Metric definitions.
"""

import re
from typing import (  # Keep standard typing for Pydantic
    Any,
    Literal,
    cast,
)

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# from ..errors import ConfigError # Not directly used here anymore for model validation
from ..log import logger
from ..sampling import SamplingConfig
from .anomaly import AnomalyDetectionConfig

# Runtime-shaped models live in `runtime_models.py`; `models.py` reached the
# 900-line limit. Re-exported so existing imports keep working.
from .runtime_models import (  # noqa: E402
    ConfigMetadata as ConfigMetadata,
)
from .runtime_models import (
    HealthConfig as HealthConfig,
)
from .runtime_models import (
    LoggingConfig as LoggingConfig,
)
from .runtime_models import (
    RuntimeConfig as RuntimeConfig,
)


class ParameterizedMetric(BaseModel):
    """Represents a metric with parameters.

    Used in YAML configs for metrics that accept runtime parameters.

    Example YAML:
        metrics:
          - name: regex_match
            parameters:
              pattern: "^[A-Z]{3}$"
              case_sensitive: true
    """

    name: str = Field(description="Registered metric name.")
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Keyword arguments validated against the metric's parameter schema.",
    )

    model_config = ConfigDict(extra="forbid")


# Union type: either a simple string or a parameterized metric
# Allows backward compatibility: "row_count" or {"name": "regex_match", "parameters": {...}}
MetricSpec = str | ParameterizedMetric


class BaseScopeOptions(BaseModel):
    """Base model for scope-specific options with optional column filtering.

    Scopes will subclass this to add their own specific options.
    Column filtering is available to all scopes.
    """

    columns: list[str] | str | None = Field(
        default=None,
        description="Column names or regex patterns to include. If not specified, all columns are included.",
    )
    exclude_columns: list[str] | str | None = Field(
        default=None,
        description="Column names or regex patterns to exclude. Applied after 'columns' filter.",
    )

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    @field_validator("columns", "exclude_columns", mode="before")
    @classmethod
    def _normalize_to_list(cls, v: Any) -> list[str] | None:
        """Convert single string to list for consistent processing."""
        if v is None:
            return None
        if isinstance(v, str):
            return [v]
        return cast(list[str], v)


class FileSource(BaseModel):
    """Configuration for a data source file.

    Attributes:
        alias: Unique identifier for this data source.
        path: File path or URL (s3://, http://).
        cols: Columns to select ("All", "None", or list of names).
        rename: Dictionary mapping old column names to new names.
        row_filter: Optional SQL-like filter expression (e.g., "age > 21").
        data_path: Path to data list within JSON/YAML structure (e.g. "results.items").
        xpath: XPath expression for extracting records from XML.
        json_prefix: ijson-style prefix for streaming large JSON files.
        json_columns_to_normalize: List of JSON/Struct columns to flatten/normalize.
        table: Table name for database or multi-component sources (e.g. SQLite).
        query: SQL query for database sources.
        sampling: Configuration for downsampling the data.
    """

    alias: str = Field(description="Unique identifier for this data source")
    path: str = Field(description="File path or URL")
    cols: list[str] | Literal["All", "None"] = Field(
        default="All",
        description="Columns to load, or 'All'/'None' for the corresponding selection.",
    )
    rename: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping from source column names to names used during validation.",
    )
    row_filter: str | None = Field(
        default=None,
        alias="row_query",
        description="Optional Polars SQL predicate applied after loading the source.",
    )
    data_path: str | None = Field(
        default=None,
        description="Dotted path selecting the record collection in JSON, YAML, or TOML.",
    )
    xpath: str | None = Field(
        default=None,
        description="XPath expression selecting record elements from an XML document.",
    )
    json_prefix: str | None = Field(
        default=None,
        description="ijson-style prefix path for streaming large JSON files. "
        "Examples: 'item' for top-level arrays, 'data.records.item' for nested arrays. "
        "When set, enables streaming mode via ijson (requires heldtospec[streaming]).",
    )
    json_columns_to_normalize: list[str] | None = Field(
        default=None,
        description="Struct or JSON columns to flatten after loading.",
    )
    table: str | None = Field(
        default=None,
        description="Table to read from a database or table-format source.",
    )
    query: str | None = Field(
        default=None,
        description="SQL query to execute instead of reading a complete table.",
    )
    sampling: SamplingConfig | None = Field(
        default=None,
        description="Optional source-level sampling configuration.",
    )

    @model_validator(mode="after")
    def _table_and_query_are_mutually_exclusive(self) -> "FileSource":
        if self.table is not None and self.query is not None:
            raise ValueError("table and query are mutually exclusive")
        return self

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class DatabaseSource(BaseModel):
    alias: str = Field(description="Unique alias used to address this query result.")
    connection_uri: str = Field(
        description="Database connection URI; use environment expansion for secrets."
    )
    query: str = Field(description="SQL query whose result becomes this source.")
    row_filter: str | None = Field(
        default=None,
        description="Optional predicate applied to the loaded query result.",
    )
    cols: list[str] | Literal["All", "None"] = Field(
        default="All",
        description="Columns to retain from the query result.",
    )
    rename: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping from query-result column names to validation names.",
    )
    sampling: SamplingConfig | None = Field(
        default=None,
        description="Optional sampling applied to the query result.",
    )

    model_config = ConfigDict(extra="forbid")


class JoinRule(BaseModel):
    """A join between two file aliases within a data source.

    `outer` is accepted and still works, but Polars renamed it to `full` in
    0.20.29 and warns on every use. Both spellings are allowed here so
    existing configs keep loading; `outer` is normalised to `full` before
    reaching Polars.
    """

    left: str = Field(description="Left join key in '<source alias>.<column>' form.")
    right: str = Field(description="Right join key in '<source alias>.<column>' form.")
    how: Literal["inner", "left", "right", "outer", "full", "cross", "semi", "anti"] = (
        Field(
            default="inner",
            description="Join strategy; 'outer' is accepted as a deprecated alias of 'full'.",
        )
    )

    model_config = ConfigDict(extra="forbid")

    @property
    def polars_how(
        self,
    ) -> Literal["inner", "left", "right", "full", "cross", "semi", "anti"]:
        """The join type as Polars spells it today."""
        return "full" if self.how == "outer" else self.how


class DataSourceDefinition(BaseModel):
    """Data source definition.

    Attributes:
        name: Data source name/alias
        files: List of file or database sources
        join: Join rules for multiple sources
    """

    name: str = Field(description="Unique dataset name referenced by validation tasks.")
    files: list[FileSource | DatabaseSource] = Field(
        description="File, table, or query sources used to construct this dataset."
    )
    join: list[JoinRule] = Field(
        default_factory=list,
        description="Ordered joins combining multiple source aliases.",
    )
    model_config = ConfigDict(extra="forbid")


class ColumnMetricRule(BaseModel):
    cols: list[str] = Field(
        description="Column names or regular-expression selectors for this metric group."
    )
    metrics: list[MetricSpec] = Field(
        description="Metrics evaluated for every selected column."
    )

    model_config = ConfigDict(extra="forbid")


class ThresholdRule(BaseModel):
    min: float | None = Field(
        default=None,
        description="Inclusive minimum accepted metric value.",
    )
    max: float | None = Field(
        default=None,
        description="Inclusive maximum accepted metric value.",
    )
    eq: float | None = Field(
        default=None,
        description="Exact accepted metric value.",
    )

    model_config = ConfigDict(extra="forbid")


class ValidatorConfig(BaseModel):
    """Configuration for a pluggable validator (11.8.4).

    Used in YAML configs to specify validators by type and parameters.
    Validators are created lazily when needed using the validator registry.

    Example YAML:
        validators:
          null_count:
            type: max
            params:
              max_value: 0
          distinct_count:
            type: range
            params:
              min_value: 10
              max_value: 1000
    """

    type: str = Field(
        ...,
        description="Validator type name from registry: 'min', 'max', 'range', 'equals', 'threshold'",
    )
    params: dict[str, Any] = Field(
        default_factory=dict, description="Parameters passed to the validator factory"
    )

    model_config = ConfigDict(extra="forbid")

    def create_validator(self) -> Any:
        """Create validator instance from this config.

        Returns:
            Validator instance

        Raises:
            KeyError: If validator type not found in registry
        """
        from ..validation.validators import get_validator

        return get_validator(self.type, **self.params)


class AnalysisTask(BaseModel):
    """Configuration for an analysis task.

    Attributes:
        name: Unique name for this task.
        data_source_name: Name (alias) of the data source to analyze (YAML key: dataset).
        scope: Validation scope strategy (e.g. "each_column", "table").
        scope_options: Additional options for the scope strategy.
        group_by: Shorthand for group_by option.
        order_by: Shorthand for order_by option.
        sample_size: Shorthand for sampling options (n).
        sample_seed: Shorthand for sampling seed.
        expr: Direct SQL expression to evaluate (added to default_metrics).
        columns: Dictionary of column-specific metrics.
        table: List of table-level metrics.
        references: Mapping of aliases to other data sources for cross-table metrics.
        default_metrics: List of metrics to apply to everything in scope.
        column_metrics: Internal list of column-specific rules.
        thresholds: Table-level metric thresholds.
        column_thresholds: Column-level metric thresholds.
        validators: Table-level validator configurations.
        column_validators: Column-level validator configurations.
        anomaly_detection: Configuration for anomaly detection.
    """

    name: str = Field(description="Unique name for this task")
    description: str | None = Field(
        default=None,
        description="Optional human-readable description of the validation task",
    )
    data_source_name: str = Field(
        serialization_alias="dataset",
        validation_alias="dataset",
        description="Name of the source dataset this task validates.",
    )
    # Scope names are registry keys, so this must remain open to third-party
    # `heldtospec.scopes` entry points. A Literal of built-ins made the documented
    # plugin mechanism impossible to use from YAML: Pydantic rejected the
    # custom name before the registry had a chance to load it.
    scope: str = Field(
        serialization_alias="scope",
        validation_alias=AliasChoices("scope", "view"),
        min_length=1,
        description="Registered scope that determines the rows and columns metrics see.",
    )

    scope_options: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("scope_options", "strategy_options"),
        description="Options passed to the selected scope implementation.",
    )
    group_by: str | list[str] | None = Field(
        default=None,
        description="Shorthand for the scope's group_by option.",
    )
    order_by: str | list[str] | None = Field(
        default=None,
        description="Shorthand for the scope's order_by option.",
    )
    sample_size: int | None = Field(
        default=None,
        description="Shorthand for the scope's row-count sampling option.",
    )
    sample_seed: int | None = Field(
        default=None,
        description="Shorthand seed for deterministic sampling.",
    )
    expr: str | None = Field(
        default=None,
        description="Shorthand Polars SQL expression added as an expr_check metric.",
    )
    columns: dict[str, list[MetricSpec]] | None = Field(
        default=None,
        description="Shorthand mapping from individual columns to their metrics.",
    )
    table: list[MetricSpec] | None = Field(
        default=None,
        description="Metrics evaluated once against the complete table.",
    )

    # Cross-table validation: references to other data sources
    references: dict[str, str] = Field(
        default_factory=dict,
        description="Alias → data_source_name mapping for cross-table metrics. "
        "Metrics that accept a 'references' parameter can access these tables.",
    )

    @model_validator(mode="after")
    def normalize_shorthands(self) -> "AnalysisTask":
        if self.group_by is not None:
            if "group_by" not in self.scope_options:
                self.scope_options["group_by"] = self.group_by
        if self.order_by is not None:
            if "order_by" not in self.scope_options:
                self.scope_options["order_by"] = self.order_by
        if self.sample_size is not None:
            if "n" not in self.scope_options:
                self.scope_options["n"] = self.sample_size
        if self.sample_seed is not None:
            if "seed" not in self.scope_options:
                self.scope_options["seed"] = self.sample_seed

        if self.expr:
            # Convert shorthand 'expr' to a parameterized metric
            # Check if already added to avoid duplication on re-validation
            has_expr = any(
                isinstance(m, ParameterizedMetric)
                and m.name == "expr_check"
                and m.parameters.get("expression") == self.expr
                for m in self.default_metrics
            )
            if not has_expr:
                metric = ParameterizedMetric(
                    name="expr_check", parameters={"expression": self.expr}
                )
                self.default_metrics.append(metric)

        if self.columns:
            for col_name, metrics in self.columns.items():
                # Check if already added to avoid duplication
                exists = any(
                    rule.cols == [col_name] and rule.metrics == metrics
                    for rule in self.column_metrics
                )
                if not exists:
                    self.column_metrics.append(
                        ColumnMetricRule(cols=[col_name], metrics=metrics)
                    )

        return self

    default_metrics: list[MetricSpec] = Field(
        default_factory=list,
        validation_alias=AliasChoices("default_metrics", "checks"),
        serialization_alias="checks",
        description="Metrics applied to the slices produced by this task's scope.",
    )
    column_metrics: list[ColumnMetricRule] = Field(
        default_factory=list,
        description="Column selectors and the metrics evaluated for each selection.",
    )
    thresholds: dict[str, ThresholdRule] = Field(
        default_factory=dict,
        description="Default accepted bounds keyed by metric name.",
    )
    column_thresholds: dict[str, dict[str, ThresholdRule]] = Field(
        default_factory=dict,
        description="Column-specific accepted bounds keyed by column and metric.",
    )

    # Pluggable validators (11.8.4) - more flexible than ThresholdRule
    validators: dict[str, ValidatorConfig] | None = Field(
        default=None,
        description="Mapping of metric names to validator configurations. "
        "Validators override thresholds if both are specified for the same metric.",
    )
    column_validators: dict[str, dict[str, ValidatorConfig]] | None = Field(
        default=None,
        description="Column-specific validator configurations: {column: {metric: config}}",
    )

    anomaly_detection: AnomalyDetectionConfig | None = Field(
        default=None,
        validation_alias=AliasChoices("anomaly_detection", "anomaly"),
        description="Optional comparison of metric values with learned history.",
    )

    @model_validator(mode="after")
    def _validate_validator_types(self) -> "AnalysisTask":
        """Refuse a `validators:` block naming a type the registry cannot build.

        This warned that `validators:` was accepted but never evaluated, which
        was true and worth saying: the same check written two ways gave

            hand-written validator -> violations = 0  exit = 0  passed = True
            hand-written threshold -> violations = 1  exit = 3  passed = False

        The open question it named - how a pluggable validator's outcome maps
        onto the `ThresholdViolation` channel every output formatter reads - is
        answered in `validation.thresholds._violation_from_outcome`, which
        reuses the three `threshold_type` values those formatters already
        understand rather than inventing a fourth. The evaluator now calls
        `apply_validators`, so the block *is* enforced and the old warning would
        be false.

        What is still worth catching here is a validator naming a type that does
        not exist: it used to surface as a `KeyError` from the registry in the
        middle of a run, long after the config was accepted.
        """
        from ..validation.validators import get_default_validator_registry

        declared: list[tuple[str, str]] = [
            (metric, config.type) for metric, config in (self.validators or {}).items()
        ]
        declared += [
            (f"{column}.{metric}", config.type)
            for column, by_metric in (self.column_validators or {}).items()
            for metric, config in by_metric.items()
        ]
        if not declared:
            return self

        registry = get_default_validator_registry()
        unknown = [
            (where, kind) for where, kind in declared if registry.get(kind) is None
        ]
        if unknown:
            available = ", ".join(registry.list_validators()) or "none"
            details = "; ".join(f"{where} -> '{kind}'" for where, kind in unknown)
            raise ValueError(
                f"Task '{self.name}' declares validators of unknown type "
                f"({details}). Available types: {available}."
            )
        return self

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    def get_effective_validators(
        self,
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """Get all validators, merging thresholds as ThresholdRuleValidators.

        Thresholds are converted to ThresholdRuleValidator instances.
        Explicit validators override threshold-derived validators for the same metric.

        Returns:
            Tuple of (global_validators, column_validators) where each is a dict
            mapping metric names to Validator instances.
        """
        from ..validation.builtin_validators import ThresholdRuleValidator

        global_validators: dict[str, Any] = {}
        col_validators: dict[str, dict[str, Any]] = {}

        # Convert thresholds to ThresholdRuleValidators (legacy support)
        for metric, rule in self.thresholds.items():
            global_validators[metric] = ThresholdRuleValidator.from_rule(rule)

        for col, threshold_rules in self.column_thresholds.items():
            col_validators[col] = {}
            for metric, rule in threshold_rules.items():
                col_validators[col][metric] = ThresholdRuleValidator.from_rule(rule)

        # Overlay explicit validators (take precedence over thresholds)
        if self.validators:
            for metric, config in self.validators.items():
                global_validators[metric] = config.create_validator()

        if self.column_validators:
            for col, validator_configs in self.column_validators.items():
                if col not in col_validators:
                    col_validators[col] = {}
                for metric, config in validator_configs.items():
                    col_validators[col][metric] = config.create_validator()

        return global_validators, col_validators


class DegradationPolicy(BaseModel):
    """Configuration for handling partial failures during execution."""

    continue_on_error: bool = Field(
        default=False,
        description="If True, execution continues even if a task or source fails.",
    )
    max_failures: int | None = Field(
        default=None,
        description="Maximum number of allowed failures before aborting. None means infinite if continue_on_error is True.",
    )
    max_failure_percentage: float | None = Field(
        default=None,
        description="Maximum percentage of allowed failures (0.0 to 1.0). Overrides max_failures if set.",
    )

    model_config = ConfigDict(extra="forbid")


class DocumentCheck(BaseModel):
    """A single check for document validation (non-tabular JSON/YAML/TOML).

    Supports JSONPath queries for extracting values and various assertions.
    """

    path: str = Field(
        ...,
        description="JSONPath expression to select value(s) from document. Examples: '$.version', '$.data.items[*].id'",
    )
    exists: bool | None = Field(
        default=None,
        description="Assert that the path exists (True) or does not exist (False).",
    )
    equals: Any | None = Field(
        default=None,
        description="Assert that the value equals this exactly.",
    )
    contains: str | None = Field(
        default=None,
        description="Assert that the string value contains this substring.",
    )
    matches: str | None = Field(
        default=None,
        description="Assert that the string value matches this regex pattern.",
    )
    type: Literal["string", "number", "boolean", "array", "object", "null"] | None = (
        Field(
            default=None,
            description="Assert the value type: 'string', 'number', 'boolean', 'array', 'object', 'null'.",
        )
    )
    min: float | None = Field(
        default=None,
        description="Assert numeric value >= min.",
    )
    max: float | None = Field(
        default=None,
        description="Assert numeric value <= max.",
    )
    min_length: int | None = Field(
        default=None,
        ge=0,
        description="Assert string length or array length >= min_length.",
    )
    max_length: int | None = Field(
        default=None,
        ge=0,
        description="Assert string length or array length <= max_length.",
    )

    @field_validator("matches")
    @classmethod
    def _valid_regex(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"invalid regular expression: {exc}") from exc
        return value

    @model_validator(mode="after")
    def _valid_assertions(self) -> "DocumentCheck":
        assertions = self.model_fields_set - {"path"}
        if not assertions:
            raise ValueError("document check must define at least one assertion")
        if self.exists is False and assertions != {"exists"}:
            raise ValueError("exists: false cannot be combined with value assertions")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min cannot be greater than max")
        if (
            self.min_length is not None
            and self.max_length is not None
            and self.min_length > self.max_length
        ):
            raise ValueError("min_length cannot be greater than max_length")
        return self

    model_config = ConfigDict(extra="forbid")


class DocumentValidation(BaseModel):
    """Validation rules for a non-tabular document (JSON, YAML, TOML).

    Used for validating API responses, configuration files, metadata, etc.

    Example YAML:
        document:
          - name: api_response_checks
            source: api_response.json
            checks:
              - path: "$.status"
                equals: "success"
              - path: "$.data.items"
                type: array
                min_length: 1
    """

    name: str = Field(
        ...,
        description="Unique name for this document validation task.",
    )
    source: str = Field(
        ...,
        description="Path or fsspec URL to a JSON, YAML, or TOML document.",
    )
    checks: list[DocumentCheck] = Field(
        ...,
        min_length=1,
        description="List of checks to perform on the document.",
    )

    model_config = ConfigDict(extra="forbid")


# Used by RootConfig's threshold validation below. It came back here from
# runtime_models.py: the extraction swept it up, and nothing there needs it.
def _metric_names(metrics: Any) -> set[str]:
    """Names of the metrics in a task field, which may hold strings or models."""
    if not metrics:
        return set()
    return {
        metric if isinstance(metric, str) else getattr(metric, "name", "")
        for metric in metrics
    }


def _carry_forward(earlier: Any, later: Any) -> Any:
    """Combine two values for one config section, later winning field by field.

    `model_fields_set` was already consulted one level up, so a config that
    never mentions `degradation:` cannot clobber a parent that does. It was not
    consulted *inside* the section, so a child mentioning it at all replaced the
    whole block, and the fields the child did not set fell back to their
    defaults rather than inheriting:

        parent:  degradation: {continue_on_error: true, max_failures: 5}
        child:   degradation: {max_failures: 99}
        result:  degradation: {continue_on_error: FALSE, max_failures: 99}

    Overriding one number silently turned degradation mode off, moving a run
    from "continue and report partial success" to "stop at the first failure".
    That is the defect the comment at the call site guards against at the top
    level -- a later config's *default* overwriting an earlier config's
    *explicit* value -- simply not applied recursively.

    Only fields the later config actually set are taken, at every depth, so
    "the child overrides the parent" still holds field by field, which is what
    a reader of that sentence expects.
    """
    if earlier is None or not isinstance(later, BaseModel):
        return later
    if type(earlier) is not type(later):
        return later
    merged = earlier.model_copy()
    for name in later.model_fields_set:
        setattr(
            merged,
            name,
            _carry_forward(getattr(earlier, name, None), getattr(later, name)),
        )
    # No need to fix up `__pydantic_fields_set__`: `model_copy` carries the
    # earlier config's, and pydantic adds to it on assignment, so the result
    # already records every field either config set. A third config merging on
    # top therefore sees the same distinction. Written explicitly at first, and
    # removed once the teeth-check showed deleting it changed nothing.
    return merged


class RootConfig(BaseModel):
    """
    Root configuration for HeldToSpec.

    Supports config inheritance and composition via extends/includes fields.

    Attributes:
        extends: Path to parent config file to inherit from (optional)
        includes: List of partial config files to merge (optional)
        metadata: Configuration metadata
        data_sources: Data source definitions
        analysis_tasks: Validation tasks
        document: Document validation tasks
        metric_packages: Custom metric packages
        degradation: Degradation policy
        outputs: Output configurations
        runtime: Runtime execution configuration
    """

    version: str | None = Field(
        default=None,
        description="Config schema version (e.g. '0.3'). Used by the migration "
        "layer to decide which upgrades to apply.",
    )
    extends: str | None = Field(
        default=None,
        description="Path to parent config file to inherit from (single inheritance)",
    )
    includes: list[str] = Field(
        default_factory=list,
        description="List of partial config files to merge (composition)",
    )

    @field_validator("version", mode="before")
    @classmethod
    def _version_to_str(cls, v: Any) -> str | None:
        """Accept `version: 1` and `version: 0.2` as well as quoted strings.

        Shipped examples use both forms (ex_custom_outputs.yaml writes `1`,
        ex_custom_source.yaml writes `"0.2"`), and versioning.py stringifies it
        before parsing, so all three are legitimate input.
        """
        return None if v is None else str(v)

    metadata: ConfigMetadata = Field(
        default_factory=ConfigMetadata,
        description="Optional metadata about this configuration (name, version, description, etc.).",
    )
    data_sources: list[DataSourceDefinition] = Field(
        default_factory=list,
        validation_alias=AliasChoices("data_sources", "sources", "datasets"),
        serialization_alias="sources",
        description="Named file, table, query, or joined datasets available to tasks.",
    )
    analysis_tasks: list[AnalysisTask] = Field(
        default_factory=list,
        validation_alias=AliasChoices("analysis_tasks", "validate", "estimators"),
        serialization_alias="validate",
        description="Validation tasks that select data, metrics, and accepted bounds.",
    )
    document: list[DocumentValidation] = Field(
        default_factory=list,
        description="Non-tabular document validation tasks (JSON, YAML, TOML files).",
    )
    metric_packages: list[str] = Field(
        default_factory=list,
        description="Trusted Python modules imported to register custom metrics.",
    )
    degradation: DegradationPolicy = Field(
        default_factory=DegradationPolicy,
        description="Policy controlling whether independent failures stop the run.",
    )
    outputs: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Ordered configured result destinations and action policies.",
    )
    runtime: RuntimeConfig = Field(
        default_factory=RuntimeConfig,
        description="Runtime execution configuration (health and logging)",
    )

    @model_validator(mode="after")
    def expand_table_shorthands(self) -> "RootConfig":
        """Turn a task's `table:` shorthand into its own table-scoped task.

        Two things used to go wrong here.

        **It ran twice.** `merge()` builds a new `RootConfig` from already
        validated tasks, so this validator saw the expansion it had already
        produced and appended it again - on every load path, not just merges::

            single file  -> ['t', 't_table_checks', 't_table_checks']
            two files    -> ['t', 't_table_checks', 't_table_checks']
            via extends  -> ['t', 't_table_checks', 't_table_checks']

        and every table metric was genuinely computed twice (two result rows,
        two distinct durations).

        **It dropped the thresholds.** The generated task carried only the
        metric list, so a gate declared next to `table:` was never applied to
        the metrics it named. The same check violates when written by hand and
        passes through the shorthand::

            table: shorthand      -> violations = 0
            written out by hand   -> violations = 1
            validators + table:   -> violations = 0

        Thresholds and validators whose metric names appear in `table:` now
        travel with them. Entries naming other metrics stay behind, since they
        belong to the parent task's own scope.
        """
        existing_names = {task.name for task in self.analysis_tasks}
        new_tasks: list[AnalysisTask] = []

        for task in self.analysis_tasks:
            new_tasks.append(task)
            if not task.table:
                continue

            generated_name = f"{task.name}_table_checks"
            if generated_name in existing_names:
                # Already expanded on an earlier validation pass, or the user
                # wrote a task by that name themselves. Either way, theirs wins.
                continue

            table_metrics = {
                metric if isinstance(metric, str) else metric.name
                for metric in task.table
            }
            carried_validators = {
                name: config
                for name, config in (task.validators or {}).items()
                if name in table_metrics
            }
            carried_thresholds = {
                name: rule
                for name, rule in task.thresholds.items()
                if name in table_metrics
            }

            new_tasks.append(
                AnalysisTask(
                    name=generated_name,
                    data_source_name=task.data_source_name,
                    scope="table",
                    default_metrics=task.table,
                    thresholds=carried_thresholds,
                    validators=carried_validators or None,
                )
            )
            existing_names.add(generated_name)

            # A gate that travelled must not also stay behind. Copying without
            # removing left the parent declaring a rule for a metric it does
            # not compute:
            #
            #   checks: [column_null_percentage]   table: [row_count]
            #   validators: {row_count: ...}
            #     -> parent task 't' kept the row_count validator
            #
            # That was inert while unmatched gates were ignored, and became a
            # hard `ConfigError` once validation moved ahead of execution and
            # started rejecting rules naming metrics the task never runs.
            #
            # A metric named in both `checks:` and `table:` is computed by both
            # tasks, so its gate belongs on both and is deliberately kept.
            own_metrics = _metric_names(task.default_metrics) | _metric_names(
                task.column_metrics
            )
            if task.validators is not None:
                for name in set(carried_validators) - own_metrics:
                    task.validators.pop(name, None)
            for name in set(carried_thresholds) - own_metrics:
                task.thresholds.pop(name, None)

        self.analysis_tasks = new_tasks
        return self

    @staticmethod
    def merge(*configs: "RootConfig") -> "RootConfig":
        merged_data_sources: dict[str, DataSourceDefinition] = {}
        merged_analysis_tasks: dict[str, AnalysisTask] = {}
        merged_outputs: list[dict[str, Any]] = []
        temp_metric_packages: set[str] = set()

        for cfg_idx, cfg in enumerate(configs):
            if cfg is None:
                continue

            # Merge Data Sources (Last wins)
            for ds_def in cfg.data_sources or []:
                if ds_def.name in merged_data_sources:
                    logger.debug(
                        f"Merging: DataSource '{ds_def.name}' from source {cfg_idx + 1} overrides previous."
                    )
                merged_data_sources[ds_def.name] = ds_def

            # Merge Analysis Tasks (Last wins)
            for task in cfg.analysis_tasks or []:
                if task.name in merged_analysis_tasks:
                    logger.debug(
                        f"Merging: AnalysisTask '{task.name}' from source {cfg_idx + 1} overrides previous."
                    )
                merged_analysis_tasks[task.name] = task

            if cfg.outputs:
                merged_outputs.extend(cfg.outputs)
            if cfg.metric_packages:
                for pkg_name in cfg.metric_packages:
                    if isinstance(pkg_name, str) and pkg_name:
                        temp_metric_packages.add(pkg_name)

        # Scalar//sub-model sections are not accumulated - the last config that
        # explicitly sets one wins. Previously they were omitted from this
        # constructor entirely, so `runtime:`, `degradation:`, `metadata:`,
        # `document:` and `version:` were silently discarded on *every* load
        # (merge runs even for a single config file).
        carried: dict[str, Any] = {}
        for cfg in configs:
            for field_name in (
                "version",
                "metadata",
                "degradation",
                "runtime",
                "document",
            ):
                # model_fields_set records what the user actually supplied, so a
                # later config's defaults don't clobber an earlier explicit value.
                if field_name in cfg.model_fields_set:
                    carried[field_name] = _carry_forward(
                        carried.get(field_name), getattr(cfg, field_name)
                    )

        return RootConfig(
            data_sources=list(merged_data_sources.values()),
            analysis_tasks=list(merged_analysis_tasks.values()),
            metric_packages=sorted(list(temp_metric_packages)),
            outputs=merged_outputs,
            **carried,
        )

    model_config = ConfigDict(populate_by_name=True, extra="forbid")
