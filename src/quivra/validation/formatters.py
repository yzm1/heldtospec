import json
from abc import ABC, abstractmethod
from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from typing import IO, Any, Dict

import yaml

from .models import ValidationResult


def _validation_serializer(obj: Any) -> Any:
    """Helper for serializing Enums and Datetimes."""
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj):
        return asdict(obj)
    return str(obj)


class ValidationFormatter(ABC):
    """Abstract base class for validation result formatters."""

    @abstractmethod
    def write(self, result: ValidationResult, stream: IO[str]) -> None:
        """Write the validation result to the stream in the specific format."""
        pass


class JsonFormatter(ValidationFormatter):
    """Formats validation results as JSON."""

    def __init__(self, indent: int = 2):
        self.indent = indent

    def write(self, result: ValidationResult, stream: IO[str]) -> None:
        # Convert to dict first using asdict logic, but we need custom encoder for leaves
        # Actually simplest is to recursively convert to dict with serializer helper
        # But json.dump default=... works well.
        json.dump(result, stream, default=_validation_serializer, indent=self.indent)
        stream.write("\n")


class YamlFormatter(ValidationFormatter):
    """Formats validation results as YAML."""

    def write(self, result: ValidationResult, stream: IO[str]) -> None:
        # We need to convert to primitives first because PyYAML
        # doesn't handle dataclasses or Enums automatically in a clean way
        # without custom representers.

        primitives = json.loads(json.dumps(result, default=_validation_serializer))
        yaml.dump(primitives, stream, sort_keys=False)
