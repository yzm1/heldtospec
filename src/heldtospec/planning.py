"""Immutable semantic execution planning.

Planning is the boundary between a mutable configuration model and runtime
work. It resolves every named component and builds source schemas before the
executor can compute a metric, then gives execution an isolated configuration
snapshot and the exact lazy source graphs that were validated.
"""

from __future__ import annotations

import inspect
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import Executor
from dataclasses import dataclass, field
from hashlib import sha256
from importlib import metadata
from types import MappingProxyType
from typing import Any

import polars as pl

from .actions import ResultAction
from .cancellation import CancellationToken
from .capabilities import MetricInputMode, ScopeCapability
from .config import AnalysisTask, FileSource, RootConfig
from .config.utils import get_all_metrics_from_task, parse_metric_spec
from .dag import build_dataset
from .document import _parse_json_path, load_document
from .errors import ConfigError, OperationCancelledError, PluginError
from .hooks.base import PipelineHook
from .plugin_contract import discover_entry_points
from .registry import get_metric_metadata
from .retry import RetryPolicy
from .sampling import SamplingConfig
from .scopes.strategies import get_scope
from .timeout import NullTimeoutContext, TimeoutContext, TimeoutExpiredError
from .validator import validate_metric_capabilities, validate_metric_parameters


@dataclass(frozen=True, slots=True, order=True)
class PluginIdentity:
    """Stable identity for a resolved implementation used by the plan."""

    group: str
    name: str
    implementation: str
    version: str
    implementation_ref: Any = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class ResourcePolicy:
    """Runtime controls that affect the reproducibility of execution."""

    degradation_mode: str
    streaming: bool
    batch_metrics: bool
    retry_policy_json: str | None
    sampling_config_json: str | None


@dataclass(frozen=True, slots=True)
class PlannedSource:
    """A resolved lazy source graph and its schema."""

    name: str
    schema: tuple[tuple[str, str], ...]
    plugins: tuple[PluginIdentity, ...]
    setup_duration_seconds: float
    frame: pl.LazyFrame = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class PlannedSourceFailure:
    """A source that preflight could not resolve under partial degradation."""

    name: str
    plugins: tuple[PluginIdentity, ...]
    error_type: str
    error: str
    setup_duration_seconds: float


@dataclass(frozen=True, slots=True)
class PlannedMetric:
    """A metric whose registry identity, parameters, and columns are resolved."""

    name: str
    parameters_json: str
    columns: tuple[str, ...]
    capabilities: tuple[str, ...]
    input_mode: MetricInputMode
    plugin: PluginIdentity


@dataclass(frozen=True, slots=True)
class PlannedValidator:
    name: str
    column: str | None
    plugin: PluginIdentity


@dataclass(frozen=True, slots=True)
class PlannedTask:
    name: str
    source: str
    scope: PluginIdentity
    columns: tuple[str, ...]
    metrics: tuple[PlannedMetric, ...]
    validators: tuple[PlannedValidator, ...]
    references: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class PlannedDocument:
    name: str
    source: str
    check_count: int


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """Complete immutable input to runtime execution."""

    plan_id: str
    config_identity: str
    config_json: str = field(repr=False)
    sources: tuple[PlannedSource, ...]
    source_failures: tuple[PlannedSourceFailure, ...]
    tasks: tuple[PlannedTask, ...]
    documents: tuple[PlannedDocument, ...]
    outputs: tuple[PluginIdentity, ...]
    hooks: tuple[PluginIdentity, ...]
    resource_policy: ResourcePolicy

    def materialize_config(self) -> RootConfig:
        """Return a fresh config snapshot; execution never receives the caller's."""
        return RootConfig.model_validate_json(self.config_json)

    def source_frames(self) -> Mapping[str, tuple[pl.LazyFrame, float]]:
        """Return the already-validated source graphs keyed in plan order."""
        return MappingProxyType(
            {
                source.name: (source.frame, source.setup_duration_seconds)
                for source in self.sources
            }
        )

    def source_errors(self) -> Mapping[str, str]:
        """Return immutable preflight failures for runtime degradation records."""
        return MappingProxyType(
            {
                failure.name: f"{failure.error_type}: {failure.error}"
                for failure in self.source_failures
            }
        )

    def hook_implementations(self) -> Mapping[str, type[PipelineHook]]:
        """Return the exact hook classes resolved during planning."""
        return MappingProxyType(
            {hook.name: hook.implementation_ref for hook in self.hooks}
        )

    def verify_implementations(self) -> None:
        """Fail if a name resolves differently than it did during planning.

        Plugin discovery may run while the executor and its hooks are being
        constructed. Execution still performs registry lookups by name, so it
        must prove those names point at the exact objects the plan resolved
        before any hook starts or metric computes.
        """
        for task in self.tasks:
            _require_same_implementation(
                task.scope,
                _implementation_identity(
                    "heldtospec.scopes",
                    task.scope.name,
                    type(get_scope(task.scope.name)),
                ),
            )
            for metric in task.metrics:
                current_metadata = get_metric_metadata(metric.name)
                _require_same_implementation(
                    metric.plugin,
                    _implementation_identity(
                        "heldtospec.metrics",
                        metric.name,
                        current_metadata.callable,
                    ),
                )
                if current_metadata.input_mode != metric.input_mode:
                    raise ConfigError(
                        f"Execution plan '{self.plan_id}' metric '{metric.name}' "
                        "input mode changed after planning"
                    )

        config_tasks = {
            task.name: task for task in self.materialize_config().analysis_tasks
        }
        for task in self.tasks:
            config_task = config_tasks[task.name]
            validators = _plan_validators(config_task, list(task.columns))
            current = {
                (validator.name, validator.column): validator.plugin
                for validator in validators
            }
            for validator in task.validators:
                try:
                    resolved = current[(validator.name, validator.column)]
                except KeyError as error:
                    raise ConfigError(
                        f"Execution plan '{self.plan_id}' validator "
                        f"'{validator.name}' changed after planning"
                    ) from error
                _require_same_implementation(validator.plugin, resolved)


def _plan_sources(
    config: RootConfig,
    build_source: Callable[..., pl.LazyFrame],
    *,
    degradation_mode: str,
    executor: Executor | None,
    retry_policy: RetryPolicy | None,
    sampling_config: SamplingConfig | None,
    cancellation_token: CancellationToken | None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None,
) -> tuple[list[PlannedSource], list[PlannedSourceFailure], dict[str, PlannedSource]]:
    planned: list[PlannedSource] = []
    failures: list[PlannedSourceFailure] = []
    by_name: dict[str, PlannedSource] = {}
    degradation = config.degradation.model_copy(
        update={"continue_on_error": degradation_mode == "allow_partial"}
    )
    for source in config.data_sources:
        _check_control_flow(cancellation_token, timeout_ctx)
        started = time.perf_counter()
        plugins = tuple(
            identity
            for item in source.files
            for identity in _source_implementation_identities(item)
        )
        try:
            frame = build_source(
                source,
                executor=executor,
                retry_policy=retry_policy,
                sampling_config=sampling_config,
                degradation_policy=degradation,
            )
            schema = frame.collect_schema()
        except (OperationCancelledError, TimeoutExpiredError):
            raise
        except (ConfigError, PluginError):
            raise
        except Exception as error:
            if degradation_mode != "allow_partial":
                raise
            failures.append(
                PlannedSourceFailure(
                    name=source.name,
                    plugins=plugins,
                    error_type=type(error).__name__,
                    error=str(error),
                    setup_duration_seconds=time.perf_counter() - started,
                )
            )
            continue
        _check_control_flow(cancellation_token, timeout_ctx)
        source_plan = PlannedSource(
            name=source.name,
            schema=tuple((name, str(dtype)) for name, dtype in schema.items()),
            plugins=plugins,
            setup_duration_seconds=time.perf_counter() - started,
            frame=frame,
        )
        planned.append(source_plan)
        by_name[source.name] = source_plan
    return planned, failures, by_name


def _plan_tasks_and_documents(
    config: RootConfig,
    source_names: set[str],
    source_by_name: dict[str, PlannedSource],
    *,
    inspect_sources: bool,
    streaming: bool,
    cancellation_token: CancellationToken | None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None,
) -> tuple[tuple[PlannedTask, ...], tuple[PlannedDocument, ...]]:
    tasks: list[PlannedTask] = []
    for task in config.analysis_tasks:
        _check_control_flow(cancellation_token, timeout_ctx)
        source = source_by_name.get(task.data_source_name) if inspect_sources else None
        tasks.append(_plan_task(task, source_names, source, streaming=streaming))

    documents: list[PlannedDocument] = []
    for document in config.document:
        _check_control_flow(cancellation_token, timeout_ctx)
        documents.append(_plan_document(document, inspect_source=inspect_sources))
        if inspect_sources:
            _check_control_flow(cancellation_token, timeout_ctx)
    return tuple(tasks), tuple(documents)


def build_execution_plan(
    config: RootConfig,
    *,
    output_actions: Iterable[ResultAction] = (),
    degradation_mode: str,
    executor: Executor | None = None,
    retry_policy: RetryPolicy | None = None,
    sampling_config: SamplingConfig | None = None,
    streaming: bool = False,
    batch_metrics: bool = True,
    inspect_sources: bool = True,
    source_builder: Callable[..., pl.LazyFrame] | None = None,
    cancellation_token: CancellationToken | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
) -> ExecutionPlan:
    """Resolve a configuration into the sole executable runtime plan.

    With ``inspect_sources=False`` the data-free portion of semantic planning
    still runs (used by configuration-only validation), but source schemas and
    column bindings remain intentionally empty and no executable source graphs
    are produced.
    """
    _check_control_flow(cancellation_token, timeout_ctx)
    config_json = json.dumps(
        config.model_dump(mode="json", by_alias=True, exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    resolved = RootConfig.model_validate_json(config_json)
    build_source = source_builder or build_dataset
    config_identity = sha256(config_json.encode("utf-8")).hexdigest()

    _require_unique("data source", [source.name for source in resolved.data_sources])
    _require_unique(
        "task",
        [
            *(task.name for task in resolved.analysis_tasks),
            *(task.name for task in resolved.document),
        ],
    )

    resource_policy = ResourcePolicy(
        degradation_mode=degradation_mode,
        streaming=streaming,
        batch_metrics=batch_metrics,
        retry_policy_json=_model_json(retry_policy),
        sampling_config_json=_model_json(sampling_config),
    )

    source_names = {source.name for source in resolved.data_sources}
    static_tasks, static_documents = _plan_tasks_and_documents(
        resolved,
        source_names,
        {},
        inspect_sources=False,
        streaming=streaming,
        cancellation_token=cancellation_token,
        timeout_ctx=timeout_ctx,
    )
    planned_sources: list[PlannedSource] = []
    source_failures: list[PlannedSourceFailure] = []
    source_by_name: dict[str, PlannedSource] = {}
    if inspect_sources:
        planned_sources, source_failures, source_by_name = _plan_sources(
            resolved,
            build_source,
            degradation_mode=degradation_mode,
            executor=executor,
            retry_policy=retry_policy,
            sampling_config=sampling_config,
            cancellation_token=cancellation_token,
            timeout_ctx=timeout_ctx,
        )
    if inspect_sources:
        planned_tasks, planned_documents = _plan_tasks_and_documents(
            resolved,
            source_names,
            source_by_name,
            inspect_sources=True,
            streaming=streaming,
            cancellation_token=cancellation_token,
            timeout_ctx=timeout_ctx,
        )
    else:
        planned_tasks, planned_documents = static_tasks, static_documents
    planned_outputs = tuple(
        _implementation_identity(
            "heldtospec.outputs",
            action.name,
            action.implementation,
        )
        for action in output_actions
    )
    planned_hooks = _plan_hooks()

    fingerprint = {
        "config_identity": config_identity,
        "sources": [
            {
                "name": source.name,
                "schema": source.schema,
                "plugins": source.plugins,
            }
            for source in planned_sources
        ],
        "source_failures": [
            {
                "name": failure.name,
                "plugins": failure.plugins,
                "error_type": failure.error_type,
                "error": failure.error,
            }
            for failure in source_failures
        ],
        "tasks": planned_tasks,
        "documents": planned_documents,
        "outputs": planned_outputs,
        "hooks": planned_hooks,
        "resource_policy": resource_policy,
    }
    plan_id = sha256(
        json.dumps(fingerprint, default=str, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return ExecutionPlan(
        plan_id=plan_id,
        config_identity=config_identity,
        config_json=config_json,
        sources=tuple(planned_sources),
        source_failures=tuple(source_failures),
        tasks=planned_tasks,
        documents=planned_documents,
        outputs=planned_outputs,
        hooks=planned_hooks,
        resource_policy=resource_policy,
    )


def _plan_task(
    task: AnalysisTask,
    source_names: set[str],
    source: PlannedSource | None,
    *,
    streaming: bool,
) -> PlannedTask:
    if task.data_source_name not in source_names:
        raise ConfigError(
            f"Task '{task.name}' references unknown data source "
            f"'{task.data_source_name}'. Available: {sorted(source_names)}"
        )
    unknown_references = sorted(set(task.references.values()) - source_names)
    if unknown_references:
        raise ConfigError(
            f"Task '{task.name}' references unknown data sources: {unknown_references}"
        )

    scope = get_scope(task.scope)
    validate_metric_capabilities(task, scope.provides_capabilities)
    available_columns = [name for name, _dtype in source.schema] if source else []
    if source is None:
        parsed_options = scope._parse_and_validate_options_structure(  # noqa: SLF001
            task.scope_options or {},
            task.name,
            configured_scope=task.scope,
        )
        resolved_columns: list[str] = []
    else:
        parsed_options = scope.get_validated_options(task, available_columns)
        resolved_columns = scope.resolve_columns(
            source.frame,
            parsed_options.columns,
            parsed_options.exclude_columns,
        )
        structural = _structural_columns(parsed_options)
        resolved_columns = [
            name
            for name in available_columns
            if name in set(resolved_columns).union(structural)
        ]
        if not resolved_columns:
            raise ConfigError(
                f"Task '{task.name}' column filters resolve to no columns"
            )
        _validate_column_bindings(task, resolved_columns)

    metric_specs = get_all_metrics_from_task(task)
    if not metric_specs:
        raise ConfigError(f"Task '{task.name}' defines no metric checks")
    if (
        task.column_metrics
        and ScopeCapability.ITERATES_OVER_COLUMNS not in scope.provides_capabilities
    ):
        raise ConfigError(
            f"Task '{task.name}' uses column-specific metrics with aggregate "
            f"scope '{task.scope}', where they cannot execute"
        )

    planned_metrics: list[PlannedMetric] = []
    for metric_name, parameters in metric_specs:
        metadata_for_metric = get_metric_metadata(metric_name)
        validate_metric_parameters(metric_name, parameters)
        _validate_metric_input_mode(
            task,
            metric_name,
            parameters,
            metadata_for_metric.input_mode,
            scope.provides_capabilities,
        )
        _validate_metric_binding(
            task,
            metadata_for_metric.callable,
            parameters,
            streaming=streaming,
            predictor_target=(
                ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR
                in scope.provides_capabilities
            ),
        )
        planned_metrics.append(
            PlannedMetric(
                name=metric_name,
                parameters_json=json.dumps(
                    parameters,
                    default=str,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                columns=_columns_for_metric(
                    task, metric_name, parameters, resolved_columns
                ),
                capabilities=tuple(
                    sorted(
                        capability.name
                        for capability in metadata_for_metric.capabilities or ()
                    )
                ),
                input_mode=metadata_for_metric.input_mode,
                plugin=_implementation_identity(
                    "heldtospec.metrics", metric_name, metadata_for_metric.callable
                ),
            )
        )

    planned_validators = _plan_validators(task, resolved_columns)
    planned_metric_names = {metric.name for metric in planned_metrics}
    validator_metric_names = {validator.name for validator in planned_validators}
    unknown_validated_metrics = sorted(validator_metric_names - planned_metric_names)
    if unknown_validated_metrics:
        raise ConfigError(
            f"Task '{task.name}' defines thresholds/validators for metrics that "
            f"will not execute: {unknown_validated_metrics}"
        )

    return PlannedTask(
        name=task.name,
        source=task.data_source_name,
        scope=_implementation_identity("heldtospec.scopes", task.scope, type(scope)),
        columns=tuple(resolved_columns),
        metrics=tuple(planned_metrics),
        validators=planned_validators,
        references=tuple(sorted(task.references.items())),
    )


def _validate_metric_input_mode(
    task: AnalysisTask,
    metric_name: str,
    parameters: Mapping[str, Any],
    input_mode: MetricInputMode,
    scope_capabilities: set[ScopeCapability],
) -> None:
    """Reject a metric/scope pairing whose invocation shape is ambiguous."""
    if input_mode is MetricInputMode.COLUMN:
        if ScopeCapability.ITERATES_OVER_COLUMNS not in scope_capabilities:
            raise ConfigError(
                f"Task '{task.name}' metric '{metric_name}' requires column input, "
                f"but aggregate scope '{task.scope}' does not iterate columns"
            )
        return

    if input_mode is MetricInputMode.PREDICTOR_TARGET:
        if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR not in scope_capabilities:
            raise ConfigError(
                f"Task '{task.name}' metric '{metric_name}' requires "
                f"predictor/target input, which scope '{task.scope}' does not provide"
            )
        return

    if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR in scope_capabilities:
        raise ConfigError(
            f"Task '{task.name}' metric '{metric_name}' requires slice input, but "
            f"scope '{task.scope}' yields predictor/target pairs"
        )

    if any(
        _metric_spec_matches(spec, metric_name, parameters)
        for rule in task.column_metrics
        for spec in rule.metrics
    ):
        raise ConfigError(
            f"Task '{task.name}' metric '{metric_name}' requires slice input and "
            "cannot be used in a column-specific rule"
        )


def _plan_validators(
    task: AnalysisTask, resolved_columns: list[str]
) -> tuple[PlannedValidator, ...]:
    global_validators, column_validators = task.get_effective_validators()
    unknown_columns = sorted(set(column_validators) - set(resolved_columns))
    if resolved_columns and unknown_columns:
        raise ConfigError(
            f"Task '{task.name}' defines column validators for unknown or filtered "
            f"columns: {unknown_columns}"
        )
    planned = [
        PlannedValidator(
            name=name,
            column=None,
            plugin=_implementation_identity("heldtospec.validators", name, validator),
        )
        for name, validator in sorted(global_validators.items())
    ]
    planned.extend(
        PlannedValidator(
            name=name,
            column=column,
            plugin=_implementation_identity("heldtospec.validators", name, validator),
        )
        for column, by_metric in sorted(column_validators.items())
        for name, validator in sorted(by_metric.items())
    )
    return tuple(planned)


def _validate_metric_binding(
    task: AnalysisTask,
    metric_callable: Callable[..., Any],
    parameters: Mapping[str, Any],
    *,
    streaming: bool,
    predictor_target: bool,
) -> None:
    signature = inspect.signature(metric_callable)
    kwargs = dict(parameters)
    accepts_kwargs = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )
    if task.references and ("references" in signature.parameters or accepts_kwargs):
        kwargs["references"] = {}
    if streaming and ("streaming" in signature.parameters or accepts_kwargs):
        kwargs["streaming"] = True
    positional = (object(), object()) if predictor_target else (object(),)
    try:
        signature.bind(*positional, **kwargs)
    except TypeError as error:
        raise ConfigError(
            f"Task '{task.name}' cannot call metric "
            f"'{getattr(metric_callable, '__name__', type(metric_callable).__name__)}': "
            f"{error}"
        ) from error


def _validate_column_bindings(task: AnalysisTask, columns: list[str]) -> None:
    for rule in task.column_metrics:
        for pattern in rule.cols:
            try:
                compiled = re.compile(pattern)
            except re.error as error:
                raise ConfigError(
                    f"Task '{task.name}' has invalid column pattern '{pattern}': {error}"
                ) from error
            if not any(
                column == pattern or compiled.fullmatch(column) for column in columns
            ):
                raise ConfigError(
                    f"Task '{task.name}' column pattern '{pattern}' matches no "
                    f"resolved column. Available: {columns}"
                )


def _columns_for_metric(
    task: AnalysisTask,
    metric_name: str,
    parameters: Mapping[str, Any],
    columns: list[str],
) -> tuple[str, ...]:
    if not columns:
        return ()
    matched: list[str] = []
    for column in columns:
        selected = task.default_metrics
        for rule in task.column_metrics:
            if any(
                column == pattern or re.fullmatch(pattern, column)
                for pattern in rule.cols
            ):
                selected = rule.metrics
                break
        if any(
            _metric_spec_matches(spec, metric_name, parameters) for spec in selected
        ):
            matched.append(column)
    return tuple(matched)


def _metric_spec_matches(
    spec: Any, metric_name: str, parameters: Mapping[str, Any]
) -> bool:
    spec_name, spec_parameters = parse_metric_spec(spec)
    return spec_name == metric_name and spec_parameters == parameters


def _structural_columns(options: Any) -> set[str]:
    columns: set[str] = set()
    for attribute in (
        "group_by",
        "order_by",
        "partition_by",
        "timestamp_col",
        "target_column",
    ):
        value = getattr(options, attribute, None)
        if isinstance(value, str):
            columns.add(value)
        elif isinstance(value, list):
            columns.update(str(item) for item in value)
    predictors = getattr(options, "predictor_columns", None)
    if isinstance(predictors, list):
        columns.update(str(item) for item in predictors)
    return columns


def _plan_document(document: Any, *, inspect_source: bool) -> PlannedDocument:
    for check in document.checks:
        _parse_json_path(check.path)
    if inspect_source:
        load_document(document.source)
    return PlannedDocument(
        name=document.name,
        source=document.source,
        check_count=len(document.checks),
    )


def _implementation_identity(
    group: str, name: str, implementation: Any
) -> PluginIdentity:
    if inspect.isclass(implementation):
        target = implementation
    elif callable(implementation):
        target = inspect.unwrap(implementation)
    else:
        target = type(implementation)
    module = getattr(target, "__module__", type(target).__module__)
    qualname = getattr(target, "__qualname__", type(target).__qualname__)
    return PluginIdentity(
        group=group,
        name=name,
        implementation=f"{module}:{qualname}",
        version=_module_version(module),
        implementation_ref=target,
    )


def _source_implementation_identities(source: Any) -> tuple[PluginIdentity, ...]:
    from .ingest.loaders import get_loader
    from .ingest.plugins import GenericFilePlugin
    from .ingest.registry import registry as source_registry
    from .ingest.utils import _get_extension

    resolved = source_registry.resolve_plugin(source)
    if resolved is None:
        raise ConfigError(
            f"No registered data-source plugin can handle source '{source.alias}'"
        )
    plugin_name, plugin = resolved
    identities = [
        _implementation_identity("heldtospec.ingest", plugin_name, type(plugin))
    ]
    if isinstance(plugin, GenericFilePlugin) and isinstance(source, FileSource):
        extension = _get_extension(source.path)
        loader = get_loader(extension)
        if loader is None:
            raise ConfigError(
                f"No registered loader can handle source '{source.alias}' "
                f"extension '{extension}'"
            )
        identities.append(
            _implementation_identity("heldtospec.loaders", extension, loader)
        )
    return tuple(identities)


def _plan_hooks() -> tuple[PluginIdentity, ...]:
    planned: list[PluginIdentity] = []
    for plugin in discover_entry_points("heldtospec.hooks"):
        implementation = plugin.load()
        if not isinstance(implementation, type) or not issubclass(
            implementation, PipelineHook
        ):
            from .errors import PluginLoadError

            raise PluginLoadError(
                f"Hook plugin '{plugin.name}' from {plugin.identity} must be a "
                "PipelineHook subclass",
                plugin_name=plugin.name,
                entry_point=f"{plugin.group}:{plugin.value}",
            )
        identity = _implementation_identity(
            "heldtospec.hooks", plugin.name, implementation
        )
        planned.append(
            PluginIdentity(
                group=identity.group,
                name=identity.name,
                implementation=identity.implementation,
                version=plugin.distribution_version,
                implementation_ref=identity.implementation_ref,
            )
        )
    return tuple(planned)


def _require_same_implementation(
    planned: PluginIdentity, current: PluginIdentity
) -> None:
    if (
        planned != current
        or planned.implementation_ref is not current.implementation_ref
    ):
        raise ConfigError(
            f"Execution plan implementation changed after planning for "
            f"{planned.group} '{planned.name}': planned "
            f"{planned.implementation}@{planned.version}, resolved "
            f"{current.implementation}@{current.version}"
        )


def _check_control_flow(
    cancellation_token: CancellationToken | None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None,
) -> None:
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()
    if timeout_ctx is not None:
        timeout_ctx.check()


def _module_version(module: str) -> str:
    if module == "heldtospec" or module.startswith("heldtospec."):
        from . import __version__

        return __version__
    package = module.partition(".")[0]
    distributions = metadata.packages_distributions().get(package, ())
    for distribution in sorted(distributions):
        try:
            return metadata.version(distribution)
        except metadata.PackageNotFoundError:
            continue
    return "unknown"


def _model_json(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "model_dump_json"):
        return str(value.model_dump_json(exclude_none=True))
    if isinstance(value, RetryPolicy):
        return json.dumps(
            {
                "max_attempts": value.max_attempts,
                "initial_delay": value.initial_delay,
                "max_delay": value.max_delay,
                "backoff_factor": value.backoff_factor,
                "jitter": value.jitter,
                "retryable_exceptions": [
                    f"{kind.__module__}.{kind.__qualname__}"
                    for kind in value.retryable_exceptions
                ],
            },
            sort_keys=True,
        )
    return json.dumps(value, default=str, sort_keys=True)


def _require_unique(kind: str, names: Iterable[str]) -> None:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for name in names:
        if name in seen:
            duplicates.add(name)
        seen.add(name)
    if duplicates:
        raise ConfigError(
            f"Duplicate {kind} names are not allowed: {sorted(duplicates)}"
        )
