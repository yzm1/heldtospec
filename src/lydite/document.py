"""Validation of hierarchical JSON, YAML, and TOML documents."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml

from .config.models import DocumentCheck, DocumentValidation
from .errors import ConfigError, DataIngestError
from .resources import ManagedFsspecFile
from .results import ExecutionStatus, TaskResult
from .validation.thresholds import ThresholdViolation

_PathToken = tuple[Literal["key", "index", "wildcard"], str | int | None]
_SIMPLE_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


@dataclass(frozen=True)
class _CheckOutcome:
    passed: bool
    actual: Any
    failures: list[str]


def _parse_json_path(path: str) -> list[_PathToken]:
    """Parse the supported deterministic JSONPath subset.

    Supported selectors are root (``$``), dotted keys, quoted bracket keys,
    zero-based array indexes, and ``[*]`` wildcards. Recursive descent,
    filters, slices, unions, and script expressions are intentionally rejected
    rather than accepted with surprising semantics.
    """
    if not path.startswith("$"):
        raise ConfigError(f"Document path must start with '$': {path!r}")

    tokens: list[_PathToken] = []
    position = 1
    while position < len(path):
        if path[position] == ".":
            position += 1
            match = _SIMPLE_KEY.match(path, position)
            if match is None:
                raise ConfigError(
                    f"Invalid dotted key at position {position} in document path {path!r}"
                )
            tokens.append(("key", match.group(0)))
            position = match.end()
            continue

        if path[position] != "[":
            raise ConfigError(
                f"Unsupported selector at position {position} in document path {path!r}"
            )

        close = path.find("]", position + 1)
        if close < 0:
            raise ConfigError(f"Unclosed bracket in document path {path!r}")
        selector = path[position + 1 : close].strip()
        if selector == "*":
            tokens.append(("wildcard", None))
        elif selector.isdigit():
            tokens.append(("index", int(selector)))
        elif (
            len(selector) >= 2
            and selector[0] == selector[-1]
            and selector[0] in {"'", '"'}
        ):
            quote = selector[0]
            raw_key = selector[1:-1]
            if quote == '"':
                try:
                    key = json.loads(selector)
                except json.JSONDecodeError as exc:
                    raise ConfigError(
                        f"Invalid quoted key in document path {path!r}: {exc.msg}"
                    ) from exc
            else:
                key = raw_key.replace("\\'", "'").replace("\\\\", "\\")
            tokens.append(("key", key))
        else:
            raise ConfigError(
                f"Unsupported bracket selector [{selector}] in document path {path!r}"
            )
        position = close + 1

    return tokens


def select_document_values(document: Any, path: str) -> list[Any]:
    """Return every value selected by the supported JSONPath subset."""
    values = [document]
    for kind, operand in _parse_json_path(path):
        selected: list[Any] = []
        for value in values:
            if kind == "key":
                if isinstance(value, dict) and operand in value:
                    selected.append(value[operand])
                continue
            if kind == "index":
                if (
                    isinstance(value, list)
                    and isinstance(operand, int)
                    and operand < len(value)
                ):
                    selected.append(value[operand])
                continue
            if kind == "wildcard":
                if isinstance(value, list):
                    selected.extend(value)
                elif isinstance(value, dict):
                    selected.extend(value.values())
        values = selected
    return values


def _document_extension(source: str) -> str:
    parsed = urlparse(source)
    return Path(parsed.path).suffix.lower()


def load_document(source: str) -> Any:
    """Load a JSON, YAML, or TOML document through fsspec."""
    extension = _document_extension(source)
    if extension not in {".json", ".yaml", ".yml", ".toml"}:
        raise ConfigError(
            f"Unsupported document type '{extension or '<none>'}' for {source!r}. "
            "Expected .json, .yaml, .yml, or .toml."
        )

    try:
        with ManagedFsspecFile(source, "rb") as handle:
            if extension == ".json":
                return json.load(handle)
            if extension in {".yaml", ".yml"}:
                return yaml.safe_load(handle)
            return _load_toml(handle)
    except ConfigError:
        raise
    except Exception as exc:
        raise DataIngestError(f"Failed to load document {source!r}: {exc}") from exc


def _load_toml(handle: ManagedFsspecFile) -> Any:
    """Use stdlib TOML where available and the core 3.10 fallback otherwise."""
    import sys

    if sys.version_info >= (3, 11):
        import tomllib

        return tomllib.load(handle)

    import tomli  # pragma: no cover - Python 3.10 only

    return tomli.load(handle)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_comparable_number(value: Any) -> bool:
    """A number that `min`/`max` can actually order.

    NaN is a float and passes `_is_number`, but every comparison against it is
    False - so `value < check.min` and `value > check.max` both reported "no
    failure" and a NaN sailed through both bounds:

        {"score": NaN}  with  min: 0, max: 100   ->  check PASSED

    JSON is the live route in, not a hypothetical one: `json.load` accepts the
    bare tokens `NaN`, `Infinity` and `-Infinity` by default, and YAML accepts
    `.nan`. Both reach here as floats.

    Infinity is deliberately *not* excluded. It orders correctly - `inf > 100`
    fails a `max` and `inf >= 0` satisfies a `min` - so it is a real value, not
    an incomparable one.

    `_is_number` is left alone so `type: number` still recognises NaN as a
    float, which is what it is. Only the ordering comparisons need this.
    """
    return _is_number(value) and not math.isnan(value)


def _matches_type(value: Any, expected: str) -> bool:
    predicates = {
        "string": lambda item: isinstance(item, str),
        "number": _is_number,
        "boolean": lambda item: isinstance(item, bool),
        "array": lambda item: isinstance(item, list),
        "object": lambda item: isinstance(item, dict),
        "null": lambda item: item is None,
    }
    return predicates[expected](value)


def _display_value(values: list[Any]) -> Any:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return values


def _evaluate_check(document: Any, check: DocumentCheck) -> _CheckOutcome:
    values = select_document_values(document, check.path)
    exists = bool(values)
    failures: list[str] = []

    if check.exists is not None and exists is not check.exists:
        failures.append(f"expected exists={check.exists}, observed exists={exists}")

    assertions = check.model_fields_set - {"path", "exists"}
    if assertions and not exists:
        failures.append("path selected no values")
        return _CheckOutcome(False, None, failures)

    for value in values:
        if "equals" in assertions and value != check.equals:
            failures.append(f"expected {check.equals!r}, observed {value!r}")
        if check.contains is not None and (
            not isinstance(value, str) or check.contains not in value
        ):
            failures.append(
                f"expected a string containing {check.contains!r}, observed {value!r}"
            )
        if check.matches is not None and (
            not isinstance(value, str) or re.search(check.matches, value) is None
        ):
            failures.append(
                f"expected a string matching {check.matches!r}, observed {value!r}"
            )
        if check.type is not None and not _matches_type(value, check.type):
            failures.append(
                f"expected type {check.type}, observed {type(value).__name__}"
            )
        if check.min is not None and (
            not _is_comparable_number(value) or value < check.min
        ):
            failures.append(f"expected number >= {check.min}, observed {value!r}")
        if check.max is not None and (
            not _is_comparable_number(value) or value > check.max
        ):
            failures.append(f"expected number <= {check.max}, observed {value!r}")
        if check.min_length is not None and (
            not isinstance(value, (str, list)) or len(value) < check.min_length
        ):
            failures.append(
                f"expected string/array length >= {check.min_length}, observed {value!r}"
            )
        if check.max_length is not None and (
            not isinstance(value, (str, list)) or len(value) > check.max_length
        ):
            failures.append(
                f"expected string/array length <= {check.max_length}, observed {value!r}"
            )

    return _CheckOutcome(not failures, _display_value(values), failures)


def validate_document(task: DocumentValidation) -> TaskResult:
    """Execute one document task and return pipeline-native records."""
    started = time.perf_counter()
    document = load_document(task.source)
    records: list[dict[str, Any]] = []
    violations: list[ThresholdViolation] = []

    for check in task.checks:
        check_started = time.perf_counter()
        outcome = _evaluate_check(document, check)
        score = 1.0 if outcome.passed else 0.0
        message = "; ".join(outcome.failures) or None
        records.append(
            {
                "task_name": task.name,
                "dataset": task.source,
                "scope": "document",
                "column": check.path,
                "metric": "document_check",
                "value": score,
                "duration_ms": (time.perf_counter() - check_started) * 1000,
                "details": {
                    "actual": outcome.actual,
                    "assertions": check.model_dump(exclude={"path"}, exclude_none=True),
                    "failures": outcome.failures,
                },
            }
        )
        if not outcome.passed:
            violations.append(
                ThresholdViolation(
                    metric="document_check",
                    column=check.path,
                    value=score,
                    threshold_type="eq",
                    threshold=1.0,
                    message=message,
                )
            )

    duration = time.perf_counter() - started
    return TaskResult(
        task_name=task.name,
        status=(ExecutionStatus.FAILURE if violations else ExecutionStatus.SUCCESS),
        records=records,
        violations=violations,
        error=(f"{len(violations)} document check(s) failed" if violations else None),
        duration_seconds=duration,
    )
