# src/quivra/config/v2/schema.py
import json
from typing import Any

from .models import RootConfigV2


def generate_json_schema() -> dict[str, Any]:
    """Generates the JSON Schema for the Quivra DSL v2."""
    return RootConfigV2.model_json_schema()


def save_schema(path: str = "quivra.schema.json") -> None:
    """Generates and saves the JSON Schema to a file."""
    schema = generate_json_schema()
    with open(path, "w") as f:
        json.dump(schema, f, indent=2)
